"""Finding a podcast's feed from its web page."""

import html.parser
import re
import unicodedata
import urllib.parse

_FEED_TYPES = {"application/rss+xml", "application/atom+xml"}
_RADIO_FRANCE = {
    "France Culture": "franceculture",
    "France Inter": "franceinter",
    "France Musique": "francemusique",
    "franceinfo": "franceinfo",
}


class _Links(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.feeds: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if (
            tag == "link"
            and "alternate" in values.get("rel", "").lower().split()
            and values.get("type", "").lower() in _FEED_TYPES
            and values.get("href")
        ):
            self.feeds.append(values["href"].strip())


def find_feed(page: bytes, page_url: str) -> str | None:
    """The first feed that a web page announces with ``<link rel="alternate">``."""
    links = _Links()
    links.feed(page.decode(errors="replace"))
    return urllib.parse.urljoin(page_url, links.feeds[0]) if links.feeds else None


def radio_france_page(title: str, station: str) -> str | None:
    """The likely page of a Radio France show. Apple lists these shows without their feed."""
    if station not in _RADIO_FRANCE:
        return None
    letters = unicodedata.normalize("NFKD", title.lower().replace("œ", "oe"))
    without_accents = "".join(c for c in letters if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", without_accents).strip("-")
    return f"https://www.radiofrance.fr/{_RADIO_FRANCE[station]}/podcasts/{slug}"
