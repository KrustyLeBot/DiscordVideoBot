"""Make a video small enough for Discord and playable in it, or make one out of photos."""
import asyncio
import json
from pathlib import Path

from .process import CommandError, run

AUDIO_BITRATE = 96_000
MIN_VIDEO_BITRATE = 120_000  # below this the picture is not worth posting
MAX_VIDEO_BITRATE = 5_000_000

PHOTO_SECONDS = 3
SLIDESHOW_MIN_SECONDS = 10  # a single photo still gets some music
SLIDESHOW_FPS = 2  # nothing moves: few frames, quick to encode
SLIDESHOW_BOX = (1080, 1920)

# One encoding at a time: each takes all the cores, and two would not fit in the container's memory
_encoding = asyncio.Lock()


async def _ffmpeg(*args: str, timeout: float) -> None:
    async with _encoding:
        code, _, err = await run("ffmpeg", "-v", "error", "-nostdin", "-y", *args, timeout=timeout)
    if code:
        raise CommandError(f"ffmpeg: {err.strip()[-300:]}")


async def _probe(path: Path) -> dict:
    code, out, err = await run(
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,codec_name,codec_tag_string,pix_fmt",
        "-of", "json", str(path), timeout=30)
    if code:
        raise CommandError(f"ffprobe: {err.strip()[-300:]}")
    return json.loads(out)


def _plays_in_discord(info: dict) -> bool:
    # Apple devices only play H.265 when it is tagged hvc1
    return all(
        ((s["codec_name"] == "h264" or (s["codec_name"], s.get("codec_tag_string")) == ("hevc", "hvc1"))
         and s.get("pix_fmt") in ("yuv420p", "yuvj420p"))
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
        await _ffmpeg(
            "-i", str(path),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", f"scale='trunc(iw*{scale}/2)*2':'trunc(ih*{scale}/2)*2',format=yuv420p", "-fpsmax", "30",
            # Constant quality, capped so the file stays under the limit
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-maxrate", f"{bitrate:.0f}", "-bufsize", f"{bitrate * 2:.0f}",
            "-c:a", "aac", "-b:a", str(AUDIO_BITRATE), "-ac", "2",
            "-movflags", "+faststart", str(target), timeout=900)
        if target.stat().st_size <= limit:
            return target
    raise CommandError(f"too long to fit in {limit // 1_000_000} MB ({duration:.0f}s)")


async def _photo_size(path: Path, slots: asyncio.Semaphore) -> tuple[int, int]:
    async with slots:
        _, out, err = await run(
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
            "-of", "csv=p=0:s=x", str(path), timeout=30)
    try:
        width, height = map(int, out.split()[0].split("x")[:2])
    except (IndexError, ValueError):
        raise CommandError(f"ffprobe: {err.strip()[-300:]}") from None
    scale = min(SLIDESHOW_BOX[0] / width, SLIDESHOW_BOX[1] / height)
    return max(int(width * scale) // 2 * 2, 2), max(int(height * scale) // 2 * 2, 2)


async def slideshow(photos: list[Path], music: Path | None, target: Path, limit: int) -> Path:
    """Show the photos one after the other, with the music looped or cut to their length.

    The bitrate is capped for `limit` bytes, so that `fit` has nothing left to do.
    """
    slots = asyncio.Semaphore(4)
    sizes = await asyncio.gather(*(_photo_size(photo, slots) for photo in photos))
    # Just big enough for all of them: no black bars when they share the same shape
    canvas = f"{max(w for w, _ in sizes)}:{max(h for _, h in sizes)}"
    frames = round(max(PHOTO_SECONDS, SLIDESHOW_MIN_SECONDS / len(photos)) * SLIDESHOW_FPS)
    duration = len(photos) * frames / SLIDESHOW_FPS
    bitrate = max(min(limit * 8 * 0.92 / duration - AUDIO_BITRATE, MAX_VIDEO_BITRATE), MIN_VIDEO_BITRATE)
    inputs, filters = [], []
    for n, (photo, (width, height)) in enumerate(zip(photos, sizes)):
        inputs += ["-threads", "1", "-i", str(photo)]
        # Each photo is decoded and scaled once, then the finished frame is repeated
        filters.append(
            f"[{n}:v]trim=end_frame=1,scale={width}:{height},pad={canvas}:-1:-1,setsar=1,format=yuv420p,"
            f"loop={frames - 1}:1:0,setpts=N/{SLIDESHOW_FPS}/TB,fps={SLIDESHOW_FPS}[p{n}]")
    chain = "".join(f"[p{n}]" for n in range(len(photos)))
    filters.append(f"{chain}concat=n={len(photos)}[v]")
    audio = []
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        audio = ["-map", f"{len(photos)}:a:0", "-c:a", "aac", "-b:a", str(AUDIO_BITRATE), "-ac", "2"]
    await _ffmpeg(
        *inputs, "-filter_complex", ";".join(filters), "-map", "[v]", *audio,
        "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "23", "-rc-lookahead", "5",
        "-maxrate", f"{bitrate:.0f}", "-bufsize", f"{bitrate * 2:.0f}",
        "-t", str(duration), "-movflags", "+faststart", str(target), timeout=300)
    return target
