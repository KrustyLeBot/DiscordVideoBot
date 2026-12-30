"""The Discord side: watch the text channels, answer with the video."""
import asyncio
import logging
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import discord
from discord.ext import tasks

from .downloader import Downloader, NoVideo
from .links import find_links, is_instagram
from .video import fit, slideshow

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
        self._upload_limit = UPLOAD_LIMIT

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
        steps: dict[str, float] = {}
        try:
            async with self._slots, message.channel.typing():
                await self._repost(message, link, steps)
            log.info("Posted %s in %.1f s (%s)", link, sum(steps.values()),
                     ", ".join(f"{name} {seconds:.1f}" for name, seconds in steps.items()))
        except NoVideo:
            log.info("No video in %s", link)
        except Exception as error:  # whatever went wrong, the bot keeps running
            log.warning("Failed on %s: %s: %s", link, type(error).__name__, error)
            try:
                await message.add_reaction(FAILED)
            except discord.HTTPException:
                pass  # message deleted, or no permission to react

    async def _repost(self, message: discord.Message, link: str, steps: dict[str, float]) -> None:
        # A boosted server allows more
        limit = max(self._upload_limit, message.guild.filesize_limit) - MARGIN
        name = "instagram.mp4" if is_instagram(link) else "tiktok.mp4"
        with tempfile.TemporaryDirectory(prefix="video-") as folder:
            for video in await self._fetch(link, Path(folder), limit, steps):
                with _timed(steps, "compression"):
                    fitted = await fit(video, limit)
                try:
                    await self._send(message, fitted, name, steps)
                except discord.HTTPException as error:
                    if error.status != 413 and error.code != 40005:
                        raise
                    log.info("Discord refused the size, compressing for %d MB", FALLBACK_LIMIT // MIB)
                    # Remembered: the next videos are not uploaded for nothing
                    self._upload_limit = FALLBACK_LIMIT
                    limit = FALLBACK_LIMIT - MARGIN
                    with _timed(steps, "compression"):
                        fitted = await fit(video, limit)
                    await self._send(message, fitted, name, steps)

    async def _fetch(self, link: str, folder: Path, limit: int, steps: dict[str, float]) -> list[Path]:
        """Download the videos, or make one out of the photos of a TikTok post."""
        with _timed(steps, "download"):
            try:
                return await self.downloader.download(link, folder, limit)
            except NoVideo as post:
                if is_instagram(link):
                    raise
                photos, music = await self.downloader.photos(post.link, folder)
        with _timed(steps, "slideshow"):
            return [await slideshow(photos, music, folder / "slideshow.mp4", limit)]

    async def _send(self, message: discord.Message, video: Path, name: str, steps: dict[str, float]) -> None:
        with _timed(steps, "upload"):
            await message.reply(file=discord.File(video, filename=name), mention_author=False)


@contextmanager
def _timed(steps: dict[str, float], name: str):
    """Add the time spent to `steps`, for the log."""
    begin = time.monotonic()
    try:
        yield
    finally:
        steps[name] = steps.get(name, 0) + time.monotonic() - begin
