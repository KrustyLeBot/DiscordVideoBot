import logging
import os
import sys

import discord

from .client import VideoBot


def main() -> None:
    discord.utils.setup_logging(level=logging.INFO, root=True)
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("DISCORD_TOKEN is empty: fill it in .env")
    try:
        VideoBot().run(token, log_handler=None)
    except discord.LoginFailure:
        sys.exit("Discord refused the token: check DISCORD_TOKEN in .env")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Enable 'Message Content Intent' in the Discord developer portal, Bot tab")


if __name__ == "__main__":
    main()
