# Discord Video Bot: docker build -t discordvideobot .
FROM python:3.13-slim-trixie
LABEL org.opencontainers.image.source="https://github.com/KrustyLeBot/DiscordVideoBot" \
      org.opencontainers.image.title="discordvideobot" \
      org.opencontainers.image.description="Discord bot that reposts TikTok and Instagram links as MP4"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY bot/ bot/
RUN python -m compileall -q bot \
 && useradd --uid 1000 --user-group --no-create-home --shell /usr/sbin/nologin bot
USER bot
CMD ["python", "-m", "bot"]
