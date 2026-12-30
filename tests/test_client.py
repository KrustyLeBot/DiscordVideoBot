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
from bot.process import CommandError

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

    async def fake_download(link, folder):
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


def test_pictures_are_ignored_silently(monkeypatch):
    msg = message()
    deliver(monkeypatch, msg, side_effect=NoVideo())
    msg.reply.assert_not_awaited()
    msg.add_reaction.assert_not_awaited()


def test_refused_size_is_retried_smaller(monkeypatch):
    msg = message()
    refusal = discord.HTTPException(Mock(status=413, reason="Too Large"), {"code": 40005, "message": "too large"})
    msg.reply.side_effect = [refusal, None]
    _, limits = deliver(monkeypatch, msg)
    assert msg.reply.await_count == 2 and limits[1] < FALLBACK_LIMIT < limits[0]
    msg.add_reaction.assert_not_awaited()


@pytest.mark.parametrize("stderr, expected", [
    ("ERROR: [Instagram] A: There is no video in this post", NoVideo),
    ("ERROR: Unsupported URL: https://www.tiktok.com/@a/photo/1?_r=1", NoVideo),
    ("ERROR: [TikTok] 1: Your IP address is blocked from accessing this post", CommandError),
])
def test_yt_dlp_errors(monkeypatch, tmp_path, stderr, expected):
    monkeypatch.setattr("bot.downloader.run", AsyncMock(return_value=(1, "", stderr)))
    with pytest.raises(expected):
        asyncio.run(Downloader().download(LINK, tmp_path))
