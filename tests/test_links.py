import pytest

from bot.links import find_links


@pytest.mark.parametrize("text, expected", [
    ("https://vm.tiktok.com/ZTR45GpSF/", "https://vm.tiktok.com/ZTR45GpSF"),
    ("look <https://vt.tiktok.com/ZSe4FqkKd> lol", "https://vt.tiktok.com/ZSe4FqkKd"),
    ("https://tiktok.com/t/ZTRC5xgJp", "https://www.tiktok.com/t/ZTRC5xgJp"),
    ("https://m.tiktok.com/@a.b-c/video/123?is_from_webapp=1", "https://www.tiktok.com/@a.b-c/video/123"),
    ("https://www.tiktok.com/@a/photo/123?lang=fr", "https://www.tiktok.com/@a/photo/123"),
    ("||https://www.instagram.com/reel/Ab_c-1/?igsh=xyz||", "https://www.instagram.com/reel/Ab_c-1"),
    ("https://instagram.com/some.one/reel/Abc/", "https://www.instagram.com/some.one/reel/Abc"),
    ("https://www.instagram.com/p/Abc", "https://www.instagram.com/p/Abc"),
    ("https://www.instagram.com/share/reel/BAxyz", "https://www.instagram.com/share/reel/BAxyz"),
])
def test_post_links(text, expected):
    assert find_links(text) == [expected]


@pytest.mark.parametrize("text", [
    "no link here",
    "https://www.tiktok.com/@someone",
    "https://www.instagram.com/someone/",
    "https://www.instagram.com/reels/audio/123/",
    "https://www.youtube.com/shorts/abc",
    "https://eviltiktok.com/t/abc",
    "https://example.com/?u=instagram.com/p/abc",
])
def test_other_text_is_ignored(text):
    assert find_links(text) == []


def test_duplicates_are_posted_once():
    text = "https://vm.tiktok.com/A https://www.instagram.com/p/B?x=1 https://vm.tiktok.com/A/ https://instagram.com/p/B"
    assert find_links(text) == ["https://vm.tiktok.com/A", "https://www.instagram.com/p/B"]
