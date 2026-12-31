"""Download the videos of a post with yt-dlp or its photos with gallery-dl, and keep both up to date."""
import asyncio
import json
import logging
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .links import is_instagram
from .process import CommandError, finish, run, start, stop

log = logging.getLogger(__name__)

COOKIES = Path("/config/cookies.txt")
MAX_VIDEOS = 4  # per post: an Instagram carousel can hold several
MAX_DURATION = 15 * 60
MAX_SOURCE = "300M"

# What yt-dlp says when a post only holds pictures
_NO_VIDEO = re.compile(
    r"There is no video in this post"
    r"|\[Instagram\].*No video formats found"
    r"|(?:Unsupported URL:|No suitable extractor.* found for URL) (?P<photos>\S+/photo/\d+)"
    r"|\[TikTok\].*Requested format is not available"
)


class NoVideo(Exception):
    """The post exists but has no video, only pictures. `link` is its address."""

    def __init__(self, link: str) -> None:
        super().__init__(link)
        self.link = link


class Downloader:
    def __init__(self) -> None:
        # Folder of the updated yt-dlp and gallery-dl; None = the versions shipped in the image
        self._updated: Path | None = None
        # A yt-dlp that is already loaded, for the next link
        self._warm: asyncio.subprocess.Process | None = None

    async def _yt_dlp(self, *args: str, timeout: float) -> tuple[int, str, str]:
        process, self._warm = self._warm, None
        if process is None or process.returncode is not None:
            process = await self._start_yt_dlp()
        try:
            return await finish(process, "yt-dlp", timeout, json.dumps(args) + "\n")
        finally:
            await self._warm_up()

    async def _start_yt_dlp(self) -> asyncio.subprocess.Process:
        return await start(sys.executable, "-m", "bot.warm", env=self._env(self._updated),
                           stdin=asyncio.subprocess.PIPE)

    async def _warm_up(self) -> None:
        if self._warm is None:
            self._warm = await self._start_yt_dlp()

    def _env(self, folder: Path | None) -> dict[str, str]:
        return {"PYTHONPATH": str(folder)} if folder else {}

    async def update(self) -> None:
        """Install the newest yt-dlp and gallery-dl next to the shipped ones: sites break old versions regularly.

        --pre selects the nightly builds of yt-dlp, where the fixes land first.
        """
        folder = Path(tempfile.mkdtemp(prefix="yt-dlp-"))
        try:
            code, _, err = await run(
                sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir", "--disable-pip-version-check",
                "--no-deps", "--pre", "--target", str(folder), "yt-dlp", "gallery-dl", timeout=300,
            )
            if code:
                raise CommandError(err.strip()[-300:])
            code, version, err = await run(
                sys.executable, "-m", "yt_dlp", "--version", timeout=60, env=self._env(folder))
            if code:
                raise CommandError(err.strip()[-300:])
        except CommandError as error:
            shutil.rmtree(folder, ignore_errors=True)
            log.warning("yt-dlp update failed, keeping the current version: %s", error)
            await self._warm_up()
            return
        previous, self._updated = self._updated, folder
        # The one waiting is the old version
        old, self._warm = self._warm, None
        if old:
            await stop(old)
        await self._warm_up()
        if previous:
            shutil.rmtree(previous, ignore_errors=True)
        log.info("yt-dlp %s ready", version.strip())

    async def download(self, link: str, folder: Path, limit: int) -> list[Path]:
        """The videos of the post, picked under `limit` bytes when the site offers that."""
        if "/photo/" in link:
            raise NoVideo(link)
        # Compressing is by far the slowest step: a smaller version made by the site beats the best one
        # (TikTok gives exact sizes, Instagram only bitrates, which yt-dlp turns into an approximate size)
        # H.264 plays everywhere in Discord. H.265 plays in the app too, except on a few devices: it only comes
        # before compressing, which takes 30 s or more on a small CPU
        under = [f"[vcodec~='^({codec})'][{size}<{limit * 95 // 100}]"
                 for codec in ("avc|h264", "hvc|hev|h265") for size in ("filesize", "filesize_approx")]
        formats = "/".join([f"bv*{fits}+ba/b{fits}" for fits in under] + ["bv*+ba/b[vcodec!=?none]"])
        args = [
            "--no-config", "--no-progress", "--no-cache-dir",
            "--use-extractors", "Instagram,generic" if is_instagram(link) else "TikTok,vm.tiktok",
            "--playlist-items", f"1:{MAX_VIDEOS}",
            "--match-filters", f"duration <=? {MAX_DURATION}", "--max-filesize", MAX_SOURCE,
            # yt-dlp would rather pick H.265
            "--format", formats, "--format-sort", "vcodec:h264,res:1080",
            "--merge-output-format", "mp4", "--remux-video", "mp4",
            "--socket-timeout", "20", "--retries", "3",
            "--output", str(folder / "%(autonumber)03d.%(ext)s"),
        ]
        if is_instagram(link) and COOKIES.is_file():
            # yt-dlp writes the cookies back, and the mounted file is read-only
            cookies = folder / "cookies.txt"
            shutil.copyfile(COOKIES, cookies)
            args += ["--cookies", str(cookies)]
        code, _, err = await self._yt_dlp(*args, "--", link, timeout=300)
        videos = sorted(folder.glob("*.mp4"))
        if videos:
            return videos
        if match := _NO_VIDEO.search(err):
            raise NoVideo(match["photos"] or link)
        errors = [line for line in err.splitlines() if line.startswith("ERROR")]
        raise CommandError(errors[-1] if errors else f"yt-dlp gave no file (exit {code}): too long or too big?")

    async def photos(self, link: str, folder: Path) -> tuple[list[Path], Path | None]:
        """The photos of a TikTok post in order, and its music if it has any."""
        code, _, err = await run(
            sys.executable, "-m", "gallery_dl", "--config-ignore", "--quiet", "--no-part",
            "--http-timeout", "20", "--retries", "2",
            "-o", "videos=false", "-o", "audio=true",
            "--directory", str(folder), "--filename", "{type}-{num:>03}.{extension}",
            "--", link, timeout=180, env=self._env(self._updated))
        photos = sorted(folder.glob("image-*"))
        if not photos:
            errors = [line for line in err.splitlines() if "[error]" in line]
            raise CommandError(errors[-1] if errors else f"gallery-dl gave no photo (exit {code})")
        return photos, next(folder.glob("audio-*"), None)
