"""The message handling, with Discord and the download faked."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from bot import client as client_module
from bot.client import FALLBACK_LIMIT, VideoBot
from bot.downloader import Downloader, NoVideo
from bot.process import CommandError, stop

LINK = "https://vm.tiktok.com/abc"


def message(content=LINK, bot=False, guild=True):
    @asynccontextmanager
    async def typing():
        yield
    return SimpleNamespace(
        content=content, author=SimpleNamespace(bot=bot),
        guild=SimpleNamespace(filesize_limit=10 * 1024 * 1024) if guild else None,
        channel=SimpleNamespace(typing=typing), reply=AsyncMock(), add_reaction=AsyncMock())


def deliver(monkeypatch, msg, **download):
    limits = []

    async def fit(video, limit):
        limits.append(limit)
        return video

    async def fake_download(link, folder, limit):
        if "side_effect" in download:
            raise download["side_effect"]
        videos = [folder / f"{n}.mp4" for n in range(download.get("count", 1))]
        for video in videos:
            video.write_bytes(b"x")
        return videos

    monkeypatch.setattr(client_module, "fit", fit)

    async def scenario():
        bot = VideoBot()
        bot.downloader.download = AsyncMock(side_effect=fake_download)
        await bot.on_message(msg)
        return bot.downloader.download

    return asyncio.run(scenario()), limits


@pytest.mark.parametrize("count", [1, 3])
def test_replies_with_each_video(monkeypatch, count):
    msg = message()
    deliver(monkeypatch, msg, count=count)
    assert msg.reply.await_count == count
    assert msg.reply.await_args.kwargs["file"].filename == "tiktok.mp4"
    msg.add_reaction.assert_not_awaited()


@pytest.mark.parametrize("msg", [message(bot=True), message(guild=False), message("hello")])
def test_ignored_messages(monkeypatch, msg):
    download, _ = deliver(monkeypatch, msg)
    download.assert_not_awaited()


def test_failure_gets_a_reaction(monkeypatch):
    msg = message()
    deliver(monkeypatch, msg, side_effect=CommandError("nope"))
    msg.reply.assert_not_awaited()
    msg.add_reaction.assert_awaited_once_with("❌")


def test_instagram_pictures_are_ignored_silently(monkeypatch):
    msg = message("https://www.instagram.com/p/abc")
    deliver(monkeypatch, msg, side_effect=NoVideo("x"))
    msg.reply.assert_not_awaited()
    msg.add_reaction.assert_not_awaited()


def test_tiktok_photos_become_a_video(monkeypatch):
    msg = message()
    photos = AsyncMock(return_value=(["photo"], "music"))

    async def slideshow(pictures, music, target, limit):
        assert (pictures, music) == (["photo"], "music")
        target.write_bytes(b"x")
        return target

    monkeypatch.setattr(Downloader, "photos", photos)
    monkeypatch.setattr(client_module, "slideshow", slideshow)
    deliver(monkeypatch, msg, side_effect=NoVideo("https://www.tiktok.com/@a/photo/1"))
    assert photos.await_args.args[0] == "https://www.tiktok.com/@a/photo/1"
    assert msg.reply.await_args.kwargs["file"].filename == "tiktok.mp4"
    msg.add_reaction.assert_not_awaited()


def test_refused_size_is_retried_smaller(monkeypatch):
    msg = message()
    refusal = discord.HTTPException(Mock(status=413, reason="Too Large"), {"code": 40005, "message": "too large"})
    msg.reply.side_effect = [refusal, None]
    _, limits = deliver(monkeypatch, msg)
    assert msg.reply.await_count == 2 and limits[1] < FALLBACK_LIMIT < limits[0]
    msg.add_reaction.assert_not_awaited()


PHOTOS = "https://www.tiktok.com/@a/photo/1"


@pytest.mark.parametrize("stderr, link", [
    ("ERROR: [Instagram] A: There is no video in this post", LINK),
    (f"ERROR: Unsupported URL: {PHOTOS}?_r=1", PHOTOS),
    (f"ERROR: No suitable extractor found for URL {PHOTOS}?_r=1", PHOTOS),
    ("ERROR: [TikTok] 1: Requested format is not available. Use --list-formats", LINK),
])
def test_posts_without_video(monkeypatch, tmp_path, stderr, link):
    monkeypatch.setattr(Downloader, "_yt_dlp", AsyncMock(return_value=(1, "", stderr)))
    with pytest.raises(NoVideo) as caught:
        asyncio.run(Downloader().download(LINK, tmp_path, 1000))
    assert caught.value.link == link


def test_photo_links_skip_yt_dlp(tmp_path):
    with pytest.raises(NoVideo):
        asyncio.run(Downloader().download(PHOTOS, tmp_path, 1000))


def test_other_errors(monkeypatch, tmp_path):
    error = "ERROR: [TikTok] 1: Your IP address is blocked from accessing this post"
    monkeypatch.setattr(Downloader, "_yt_dlp", AsyncMock(return_value=(1, "", error)))
    with pytest.raises(CommandError, match="blocked"):
        asyncio.run(Downloader().download(LINK, tmp_path, 1000))


def test_yt_dlp_is_loaded_ahead():
    async def scenario():
        downloader = Downloader()
        results = [await downloader._yt_dlp("--version", timeout=60)]
        waiting = downloader._warm
        results.append(await downloader._yt_dlp("--version", timeout=60))
        assert waiting.returncode == 0 and downloader._warm is not waiting
        await stop(downloader._warm)
        return results

    first, second = asyncio.run(scenario())
    assert first == second and first[0] == 0 and first[1].startswith("20")
