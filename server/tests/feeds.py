"""Builders for test feeds (RSS 2.0 + iTunes namespace)."""

import datetime as dt
from email.utils import format_datetime


def item(
    title: str,
    *,
    guid: str | None = None,
    date: dt.datetime | None = None,
    url: str | None = None,
    mime: str = "audio/mpeg",
    duration: str | None = "10:00",
    extra: str = "",
) -> str:
    parts = [f"<title>{title}</title>"]
    if guid is not None:
        parts.append(f"<guid isPermaLink='false'>{guid}</guid>")
    if date is not None:
        parts.append(f"<pubDate>{format_datetime(date)}</pubDate>")
    if url is not None:
        parts.append(f'<enclosure url="{url}" type="{mime}" length="1234"/>')
    if duration is not None:
        parts.append(f"<itunes:duration>{duration}</itunes:duration>")
    return "<item>" + "".join(parts) + extra + "</item>"


def rss(*items: str, title: str = "Test Show", prolog: str = "") -> str:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>{prolog}'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
        f"<title>{title}</title><link>https://show.test/</link><itunes:author>Someone</itunes:author>"
        '<itunes:image href="https://show.test/art.jpg"/>' + "".join(items) + "</channel></rss>"
    )


def day(n: int) -> dt.datetime:
    return dt.datetime(2026, 1, 1, 8, tzinfo=dt.UTC) + dt.timedelta(days=n)
