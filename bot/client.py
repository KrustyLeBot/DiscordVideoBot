"""The Discord side: watch the text channels, answer with the video."""
import asyncio
import logging
import tempfile
from pathlib import Path

import discord
from discord.ext import tasks

from .downloader import Downloader, NoVideo
from .links import find_links, is_instagram
from .video import fit

log = logging.getLogger(__name__)

MIB = 1024 * 1024
# Discord allows 20 MB per file since August 2026, but does not document it for bots:
# when it refuses a file, the video is compressed for the former limit instead.
UPLOAD_LIMIT = 20 * MIB
FALLBACK_LIMIT = 10 * MIB
MARGIN = 100 * 1024  # the rest of the request counts too
FAILED = "❌"


class VideoBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.downloader = Downloader()
        self._slots = asyncio.Semaphore(2)

    async def setup_hook(self) -> None:
        self.update_downloader.start()

    @tasks.loop(hours=24)
    async def update_downloader(self) -> None:
        await self.downloader.update()

    async def on_ready(self) -> None:
        log.info("Connected, watching %d server(s)", len(self.guilds))

    async def on_message(self, message: discord.Message) -> None:
        # Bots are skipped, this one included: no loops
        if message.guild is None or message.author.bot:
            return
        for link in find_links(message.content):
            await self._handle(message, link)

    async def _handle(self, message: discord.Message, link: str) -> None:
        try:
            async with self._slots, message.channel.typing():
                await self._repost(message, link)
            log.info("Posted %s", link)
        except NoVideo:
            log.info("No video in %s", link)
        except Exception as error:  # whatever went wrong, the bot keeps running
            log.warning("Failed on %s: %s: %s", link, type(error).__name__, error)
            try:
                await message.add_reaction(FAILED)
            except discord.HTTPException:
                pass  # message deleted, or no permission to react

    async def _repost(self, message: discord.Message, link: str) -> None:
        with tempfile.TemporaryDirectory(prefix="video-") as folder:
            for video in await self.downloader.download(link, Path(folder)):
                name = "instagram.mp4" if is_instagram(link) else "tiktok.mp4"
                # A boosted server allows more
                limit = max(UPLOAD_LIMIT, message.guild.filesize_limit)
                try:
                    await self._send(message, await fit(video, limit - MARGIN), name)
                except discord.HTTPException as error:
                    if error.status != 413 and error.code != 40005:
                        raise
                    log.info("Discord refused the size, compressing for %d MB", FALLBACK_LIMIT // MIB)
                    await self._send(message, await fit(video, FALLBACK_LIMIT - MARGIN), name)

    async def _send(self, message: discord.Message, video: Path, name: str) -> None:
        await message.reply(file=discord.File(video, filename=name), mention_author=False)
