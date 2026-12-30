"""Make a video small enough for Discord, and playable in it."""
import json
from pathlib import Path

from .process import CommandError, run

AUDIO_BITRATE = 96_000
MIN_VIDEO_BITRATE = 120_000  # below this the picture is not worth posting
MAX_VIDEO_BITRATE = 5_000_000


async def _probe(path: Path) -> dict:
    code, out, err = await run(
        "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,pix_fmt",
        "-of", "json", str(path), timeout=30)
    if code:
        raise CommandError(f"ffprobe: {err.strip()[-300:]}")
    return json.loads(out)


def _plays_in_discord(info: dict) -> bool:
    return all(
        (s["codec_name"] == "h264" and s.get("pix_fmt") in ("yuv420p", "yuvj420p"))
        if s["codec_type"] == "video" else s["codec_name"] in ("aac", "mp3")
        for s in info["streams"] if s["codec_type"] in ("video", "audio")
    )


def _short_side(bitrate: float) -> int:
    if bitrate < 700_000:
        return 480
    return 720 if bitrate < 2_500_000 else 1080


async def fit(path: Path, limit: int) -> Path:
    """Return `path` itself when it is fine as it is, or a re-encoded copy under `limit` bytes."""
    info = await _probe(path)
    if path.stat().st_size <= limit and _plays_in_discord(info):
        return path
    duration = max(float(info["format"].get("duration", 0)), 1)
    target = path.with_name(f"{path.stem}-{limit}.mp4")
    # The second try only happens when the encoder overshoots
    for margin in (0.92, 0.75):
        bitrate = min(limit * 8 * margin / duration - AUDIO_BITRATE, MAX_VIDEO_BITRATE)
        if bitrate < MIN_VIDEO_BITRATE:
            break
        side = _short_side(bitrate)
        scale = f"min(1,{side}/min(iw,ih))"
        code, _, err = await run(
            "ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(path),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", f"scale='trunc(iw*{scale}/2)*2':'trunc(ih*{scale}/2)*2',format=yuv420p", "-fpsmax", "30",
            # Constant quality, capped so the file stays under the limit
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-maxrate", f"{bitrate:.0f}", "-bufsize", f"{bitrate * 2:.0f}",
            "-c:a", "aac", "-b:a", str(AUDIO_BITRATE), "-ac", "2",
            "-movflags", "+faststart", str(target), timeout=900)
        if code:
            raise CommandError(f"ffmpeg: {err.strip()[-300:]}")
        if target.stat().st_size <= limit:
            return target
    raise CommandError(f"too long to fit in {limit // 1_000_000} MB ({duration:.0f}s)")
