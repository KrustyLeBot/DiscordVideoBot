"""Real ffmpeg runs on generated clips."""
import asyncio
import subprocess

import pytest

from bot.process import CommandError, run
from bot.video import _plays_in_discord, _probe, fit, slideshow


def clip(path, seconds, *codec, size="720x1280"):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={seconds},noise=alls=40:allf=t",
         "-f", "lavfi", "-i", f"sine=d={seconds}", "-c:a", "aac", "-pix_fmt", "yuv420p", *codec, str(path)], check=True)
    return path


def test_good_video_is_left_alone(tmp_path):
    video = clip(tmp_path / "a.mp4", 1, "-c:v", "libx264", "-preset", "ultrafast")
    assert asyncio.run(fit(video, 50_000_000)) == video


def test_h265_is_left_alone_when_apple_can_play_it(tmp_path):
    video = clip(tmp_path / "a.mp4", 1, "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=none",
                 "-tag:v", "hvc1")
    assert asyncio.run(fit(video, 50_000_000)) == video


def test_big_video_is_compressed_under_the_limit(tmp_path):
    video = clip(tmp_path / "a.mp4", 8, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20")
    limit = 1_000_000
    assert video.stat().st_size > limit
    result = asyncio.run(fit(video, limit))
    assert result != video and result.stat().st_size <= limit
    assert _plays_in_discord(asyncio.run(_probe(result)))


def test_other_codec_and_odd_size_become_h264(tmp_path):
    video = clip(tmp_path / "a.mp4", 1, "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=none",
                 size="1082x1922")
    result = asyncio.run(fit(video, 50_000_000))
    assert result != video and _plays_in_discord(asyncio.run(_probe(result)))


def test_hopeless_video_fails(tmp_path):
    video = clip(tmp_path / "a.mp4", 5, "-c:v", "libx264", "-preset", "ultrafast")
    with pytest.raises(CommandError, match="too long"):
        asyncio.run(fit(video, 50_000))


def test_child_never_sees_the_token_and_timeouts_kill(monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "secret")
    assert "secret" not in asyncio.run(run("env", timeout=5))[1]
    with pytest.raises(CommandError, match="timed out"):
        asyncio.run(run("sleep", "30", timeout=0.2))


def photo(path, size):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}", "-frames:v", "1", str(path)],
                   check=True)
    return path


@pytest.mark.parametrize("names, seconds", [(["a.jpg"], 10), (["a.jpg", "b.webp", "c.png", "d.jpg"], 12)])
@pytest.mark.parametrize("with_music", [True, False])
def test_slideshow(tmp_path, names, seconds, with_music):
    photos = [photo(tmp_path / name, size) for name, size in zip(names, ["1080x1440", "601x333", "900x1600", "50x50"])]
    music = tmp_path / "m.mp3"  # shorter than the slideshow: it loops
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(music)], check=True)
    result = asyncio.run(slideshow(photos, music if with_music else None, tmp_path / "out.mp4", 10_000_000))
    info = asyncio.run(_probe(result))
    assert _plays_in_discord(info)
    assert [s["codec_type"] for s in info["streams"]] == ["video", "audio"][:1 + with_music]
    assert float(info["format"]["duration"]) == pytest.approx(seconds, abs=0.3)
