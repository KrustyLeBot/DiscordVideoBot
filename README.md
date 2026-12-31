# Discord Video Bot

A small Discord bot. When someone posts a TikTok or Instagram link in a text channel, it downloads the video and
replies with the MP4, so nobody needs the app or an account to watch it.

- Works in every text channel and thread the bot can see. Private messages are ignored.
- TikTok photo posts become an MP4: 3 seconds per photo, with the post's music. Instagram posts with only pictures are
  ignored.
- The best H.264 version under Discord's size limit is picked, or else the best H.265 one, which a few devices cannot
  play. When there is none, the video is compressed, which is slower.
  Videos longer than 15 minutes are refused.
- Posts with several videos: the first 4 items are looked at.
- A ❌ reaction means the download failed; the reason is in the container's logs.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) does the downloads. The bot fetches its newest nightly build at startup and
  every 24 hours, because TikTok and Instagram regularly break older versions. The photos come from
  [gallery-dl](https://github.com/mikf/gallery-dl), updated the same way.
- The logs give the time spent on each step of every post.

## Create the bot on Discord

1. [Developer portal](https://discord.com/developers/applications) > **New Application**. The name cannot contain "Discord": `VideoBot` works.
2. **Bot** tab: enable **Message Content Intent**, then **Reset Token** and keep the token for the `.env`.
3. **OAuth2 > URL Generator**: check `bot`, then View Channels, Send Messages, Send Messages in Threads, Attach Files,
   Read Message History and Add Reactions. Open the generated URL and pick the server.
4. For a private channel, add the bot's role to the channel's permissions.

## Deploy

1. Download `docker-compose.yml` and `env.example` from the
   [latest release](https://github.com/KrustyLeBot/DiscordVideoBot/releases/latest) into one folder.
2. Rename `env.example` to `.env` and fill in `DISCORD_TOKEN`.
3. `docker compose up -d`

To update: `docker compose pull && docker compose up -d`.

## Instagram asks for a login

Instagram limits anonymous downloads. If its links often get a ❌, use the cookies of a secondary account:

1. Create a `config` folder next to `docker-compose.yml`.
2. Export the cookies to `config/cookies.txt`, readable by uid 1000. A browser extension that writes the Netscape
   `cookies.txt` format does it.
3. Uncomment the `volumes` lines in `docker-compose.yml`, then `docker compose up -d`.

Later changes to the file need no restart. The account may get restricted by Instagram: do not use your main one.

## Development

Every push to `main` runs the tests, publishes `ghcr.io/krustylebot/discordvideobot` (`latest` and the build number)
and creates a release. Locally, with ffmpeg installed:

```bash
pip install -r requirements.txt -r tests/requirements.txt
python -m pytest
```
