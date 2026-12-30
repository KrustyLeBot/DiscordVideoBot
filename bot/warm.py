"""A yt-dlp process started ahead of time: importing it takes seconds on a small NAS.

It waits for its arguments, as one JSON line on stdin, and leaves if the bot goes away first.
"""
import json
import sys

import yt_dlp

if __name__ == "__main__":
    if line := sys.stdin.readline():
        yt_dlp.main(json.loads(line))
