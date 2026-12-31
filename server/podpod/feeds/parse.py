"""Podcast feed parsing (RSS 2.0 + iTunes namespace), as a pure function over bytes.

feedparser does the XML; this module turns its loose dictionaries into what podpod stores.
It's synchronous and CPU-bound: call it through ``anyio.to_thread``.
"""

import calendar
import dataclasses
import datetime as dt
import hashlib
import html
import re
import urllib.parse
from typing import Any

import feedparser

VIDEO_EXTENSIONS = (".mp4", ".m4v", ".mov", ".webm", ".mkv")
AUDIO_EXTENSIONS = (".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac")
# Anything longer is a mistake in the feed.
MAX_DURATION_S = 7 * 86400
MAX_DB_INT = 2**63 - 1
_SPACES = re.compile(r"\s+")
_NAME_AND_EMAIL = re.compile(r"(?P<name>.*?)\s*\(\S+@\S+\)|\S+@\S+\s*\((?P<other_name>.*)\)")


class FeedParseError(Exception):
    pass


@dataclasses.dataclass(frozen=True)
class ParsedEpisode:
    guid_hash: str
    guid: str | None
    title: str
    pub_date: dt.datetime | None
    enclosure_url: str
    enclosure_type: str | None
    enclosure_length: int | None
    is_video: bool
    duration_s: int | None
    itunes_episode: int | None
    itunes_season: int | None
    episode_type: str | None
    link: str | None
    image_url: str | None
    description: str | None
    feed_index: int


@dataclasses.dataclass(frozen=True)
class ParsedFeed:
    title: str | None
    author: str | None
    artwork_url: str | None
    link: str | None
    description: str | None
    episodes: list[ParsedEpisode] = dataclasses.field(default_factory=list)


def episode_identity(guid: str | None, enclosure_url: str | None, title: str, pub: str | None) -> str:
    """Stable hash identifying an episode within its feed.

    GUID instability is the classic cause of "old episodes reappear as new". Preference:
    the <guid> (whitespace-trimmed: hosts re-serialise feeds); else the enclosure URL
    without query string or fragment (tracking parameters change per fetch); else
    title + publication date.
    """
    if guid and guid.strip():
        basis = "guid:" + guid.strip()
    elif enclosure_url:
        parts = urllib.parse.urlsplit(enclosure_url.strip())
        basis = "url:" + urllib.parse.urlunsplit(
            (parts.scheme.lower(), parts.netloc.lower(), parts.path, "", "")
        )
    else:
        basis = "title:" + _SPACES.sub(" ", title.strip().casefold()) + "|" + (pub or "")
    return hashlib.sha1(basis.encode(), usedforsecurity=False).hexdigest()


def parse_duration(value: Any) -> int | None:
    """itunes:duration is "HH:MM:SS", "MM:SS", or seconds (sometimes with decimals)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        return None
    if len(parts) > 3 or any(p < 0 for p in parts):
        return None
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    # Also false for NaN and infinity, which float() accepts.
    return round(seconds) or None if seconds <= MAX_DURATION_S else None


def _int(value: Any) -> int | None:
    try:
        number = int(str(value).strip())
    except ValueError:
        return None
    return number if abs(number) <= MAX_DB_INT else None


def _date(struct: Any) -> dt.datetime | None:
    if not struct:
        return None
    try:
        return dt.datetime.fromtimestamp(calendar.timegm(struct), dt.UTC)
    except OverflowError, ValueError, TypeError:
        return None


def _enclosure(entry: Any) -> tuple[str, str | None, int | None] | None:
    """The entry's audio (or video) file: the first enclosure that looks like media."""
    candidates = [
        link for link in entry.get("links", []) if link.get("rel") == "enclosure" and link.get("href")
    ]
    for link in candidates:
        mime = (link.get("type") or "").lower() or None
        path = urllib.parse.urlsplit(link["href"]).path.lower()
        if (mime and mime.startswith(("audio/", "video/"))) or path.endswith(
            AUDIO_EXTENSIONS + VIDEO_EXTENSIONS
        ):
            return link["href"].strip(), mime, _int(link.get("length")) or None
    return None


def _is_video(url: str, mime: str | None) -> bool:
    if mime:
        return mime.startswith("video/")
    return urllib.parse.urlsplit(url).path.lower().endswith(VIDEO_EXTENSIONS)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _plain(value: Any) -> str | None:
    """For titles and names, which some feeds escape twice."""
    return _text(html.unescape(str(value))) if value is not None else None


def _description(entry: Any) -> str | None:
    """The longest one: feeds often have both a summary and the full notes."""
    texts = [entry.get("summary"), *(content.get("value") for content in entry.get("content", []))]
    return max(filter(None, map(_text, texts)), key=len, default=None)


def _author(meta: Any) -> str | None:
    """Feedparser adds the owner's email: "Someone (someone@show.test)"."""
    author = _plain(meta.get("author")) or _plain(meta.get("itunes_author"))
    match = _NAME_AND_EMAIL.fullmatch(author or "")
    return (match["name"] or match["other_name"] or None) if match else author


def parse_feed(body: bytes) -> ParsedFeed:
    parsed = feedparser.parse(body, resolve_relative_uris=False, sanitize_html=True)
    meta = parsed.get("feed", {})
    # feedparser reads anything XML-ish; `version` is empty unless it recognised a feed format.
    if not parsed.get("version"):
        reason = parsed.get("bozo_exception")
        msg = f"not a feed ({reason})" if reason else "not a feed"
        raise FeedParseError(msg)

    image = meta.get("image") or {}
    episodes: list[ParsedEpisode] = []
    seen: set[str] = set()
    for index, entry in enumerate(parsed.get("entries", [])):
        enclosure = _enclosure(entry)
        if enclosure is None:
            continue  # blog posts, announcements: nothing to play
        url, mime, length = enclosure
        title = _plain(entry.get("title")) or "(untitled)"
        guid = _text(entry.get("id"))
        guid_hash = episode_identity(guid, url, title, _text(entry.get("published")))
        if guid_hash in seen:
            continue  # duplicate items exist in the wild; the first (newest) wins
        seen.add(guid_hash)
        episodes.append(
            ParsedEpisode(
                guid_hash=guid_hash,
                guid=guid,
                title=title,
                pub_date=_date(entry.get("published_parsed") or entry.get("updated_parsed")),
                enclosure_url=url,
                enclosure_type=mime,
                enclosure_length=length,
                is_video=_is_video(url, mime),
                duration_s=parse_duration(entry.get("itunes_duration")),
                itunes_episode=_int(entry.get("itunes_episode")),
                itunes_season=_int(entry.get("itunes_season")),
                episode_type=(_text(entry.get("itunes_episodetype")) or "").lower() or None,
                link=_text(entry.get("link")),
                image_url=_text((entry.get("image") or {}).get("href")),
                description=_description(entry),
                feed_index=index,
            )
        )

    return ParsedFeed(
        title=_plain(meta.get("title")),
        author=_author(meta),
        artwork_url=_text(image.get("href")) or _text(image.get("url")),
        link=_text(meta.get("link")),
        description=_text(meta.get("summary") or meta.get("subtitle")),
        episodes=episodes,
    )
