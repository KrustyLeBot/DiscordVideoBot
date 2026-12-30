"""Find the TikTok and Instagram post links in a message."""
import re

_LINK = re.compile(
    r"""https?://(?:
        (?P<tiktok_short>(?:vm|vt)\.tiktok\.com/\w+)
      | (?:www\.|m\.)?(?P<tiktok>tiktok\.com/(?:t/\w+|@[\w.-]*/(?:video|photo)/\d+))
      | (?:www\.|m\.)?(?P<instagram>instagram\.com/
            (?:share/(?:reel/|p/)?[\w-]+|(?:[\w.]+/)?(?:p|tv|reels?)/(?!audio/)[\w-]+))
    )""",
    re.IGNORECASE | re.VERBOSE,
)


def find_links(text: str) -> list[str]:
    """Post links in order, without duplicates or tracking parameters."""
    links = []
    for match in _LINK.finditer(text):
        # yt-dlp only knows the www host for full links
        if match["tiktok_short"]:
            link = f"https://{match['tiktok_short']}"
        else:
            link = f"https://www.{match['tiktok'] or match['instagram']}"
        if link not in links:
            links.append(link)
    return links


def is_instagram(link: str) -> bool:
    return link.startswith("https://www.instagram.com/")
