"""Run yt-dlp, gallery-dl, ffmpeg and pip as child processes."""
import asyncio
import os


class CommandError(Exception):
    """The command failed or ran out of time."""


async def start(*args: str, env: dict[str, str] | None = None, stdin: int = asyncio.subprocess.DEVNULL):
    """Start a child process. The Discord token is never passed on to it."""
    child_env = {k: v for k, v in os.environ.items() if k != "DISCORD_TOKEN"} | (env or {})
    return await asyncio.create_subprocess_exec(
        *args,
        env=child_env,
        stdin=stdin,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        # its own process group: yt-dlp starts ffmpeg, and both must die on a timeout
        start_new_session=True,
    )


async def stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        try:
            os.killpg(process.pid, 9)
        except ProcessLookupError:
            pass
        await process.wait()


async def finish(process: asyncio.subprocess.Process, name: str, timeout: float,
                 text: str | None = None) -> tuple[int, str, str]:
    """Send `text` on stdin, wait for the end and return (exit code, stdout, stderr)."""
    try:
        out, err = await asyncio.wait_for(process.communicate(text.encode() if text else None), timeout)
    except TimeoutError:
        raise CommandError(f"{name} timed out after {timeout:.0f}s") from None
    finally:
        await stop(process)
    return process.returncode, out.decode(errors="replace"), err.decode(errors="replace")


async def run(*args: str, timeout: float, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    return await finish(await start(*args, env=env), args[0], timeout)
