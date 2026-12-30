"""Run yt-dlp, ffmpeg and pip as child processes."""
import asyncio
import os


class CommandError(Exception):
    """The command failed or ran out of time."""


async def run(*args: str, timeout: float, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    """Return (exit code, stdout, stderr). The Discord token is never passed on to the child."""
    child_env = {k: v for k, v in os.environ.items() if k != "DISCORD_TOKEN"} | (env or {})
    process = await asyncio.create_subprocess_exec(
        *args,
        env=child_env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        # its own process group: yt-dlp starts ffmpeg, and both must die on a timeout
        start_new_session=True,
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(), timeout)
    except TimeoutError:
        raise CommandError(f"{args[0]} timed out after {timeout:.0f}s") from None
    finally:
        if process.returncode is None:
            try:
                os.killpg(process.pid, 9)
            except ProcessLookupError:
                pass
            await process.wait()
    return process.returncode, out.decode(errors="replace"), err.decode(errors="replace")
