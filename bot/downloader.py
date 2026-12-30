"""Download the videos of a post with yt-dlp, and keep yt-dlp up to date."""
import logging
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .links import is_instagram
from .process import CommandError, run

log = logging.getLogger(__name__)

COOKIES = Path("/config/cookies.txt")
MAX_VIDEOS = 4  # per post: an Instagram carousel can hold several
MAX_DURATION = 15 * 60
MAX_SOURCE = "300M"

# What yt-dlp says when a post only holds pictures
_NO_VIDEO = re.compile(
    r"There is no video in this post"
    r"|\[Instagram\].*No video formats found"
    r"|Unsupported URL: \S*/photo/"
    r"|\[TikTok\].*Requested format is not available"
)


class NoVideo(Exception):
    """The post exists but has no video, only pictures."""


class Downloader:
    def __init__(self) -> None:
        # Folder of an updated yt-dlp; None = the version shipped in the image
        self._updated: Path | None = None

    def _env(self, folder: Path | None) -> dict[str, str]:
        return {"PYTHONPATH": str(folder)} if folder else {}

    async def update(self) -> None:
        """Install the newest yt-dlp next to the shipped one: sites break old versions regularly.

        --pre selects the nightly builds, where the fixes land first.
        """
        folder = Path(tempfile.mkdtemp(prefix="yt-dlp-"))
        try:
            code, _, err = await run(
                sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir", "--disable-pip-version-check",
                "--no-deps", "--pre", "--target", str(folder), "yt-dlp", timeout=300,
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
            return
        previous, self._updated = self._updated, folder
        if previous:
            shutil.rmtree(previous, ignore_errors=True)
        log.info("yt-dlp %s ready", version.strip())

    async def download(self, link: str, folder: Path) -> list[Path]:
        args = [
            sys.executable, "-m", "yt_dlp", "--no-config", "--no-progress", "--no-cache-dir",
            "--use-extractors", "TikTok,vm.tiktok,Instagram,generic",
            "--playlist-items", f"1:{MAX_VIDEOS}",
            "--match-filters", f"duration <=? {MAX_DURATION}", "--max-filesize", MAX_SOURCE,
            # H.264 plays everywhere in Discord; yt-dlp would rather pick H.265
            "--format", "bv*+ba/b", "--format-sort", "vcodec:h264,res:1080",
            "--merge-output-format", "mp4", "--remux-video", "mp4",
            "--socket-timeout", "20", "--retries", "3",
            "--output", str(folder / "%(autonumber)03d.%(ext)s"),
        ]
        if is_instagram(link) and COOKIES.is_file():
            # yt-dlp writes the cookies back, and the mounted file is read-only
            cookies = folder / "cookies.txt"
            shutil.copyfile(COOKIES, cookies)
            args += ["--cookies", str(cookies)]
        code, _, err = await run(*args, "--", link, timeout=300, env=self._env(self._updated))
        videos = sorted(folder.glob("*.mp4"))
        if videos:
            return videos
        if _NO_VIDEO.search(err):
            raise NoVideo
        errors = [line for line in err.splitlines() if line.startswith("ERROR")]
        raise CommandError(errors[-1] if errors else f"yt-dlp gave no file (exit {code}): too long or too big?")
