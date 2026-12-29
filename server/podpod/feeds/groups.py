"""Finds multi-part releases ("The Fall of Rome 2/4") from episode titles (docs/DESIGN.md §4.4).

Two signals: parts with the same series name, then, for parts that each have their own title,
consecutive numbers in consecutive releases.

A pure function over a feed's episodes. Wrongly grouping is worse than missing a group, since a
group plays without interruption: anything ambiguous is left alone.
"""

import datetime as dt
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

MAX_PARTS = 20
# Parts further apart than this belong to different runs: "Listener questions, part 7" two years
# after part 6, or a rerun of the whole series.
MAX_GAP = dt.timedelta(days=60)

_WORDS = {w: n for n, w in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight"], 1)}
_NUMBER = rf"(?P<index>\d{{1,2}}|{'|'.join(_WORDS)})"
_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"(?<![\d/])(?P<index>\d{1,2})\s*/\s*(?P<total>\d{1,2})(?![\d/])",
        r"\b(?:part|partie|episode|épisode|ep\.?|volet)\s*(?P<index>\d{1,2})\s*(?:sur|of)\s*(?P<total>\d{1,2})\b",
        rf"\b(?:part|partie|pt\.?)\s*{_NUMBER}\b",
    )
]

_EPISODE_NUMBER = re.compile(r"^\W*(?:ep(?:isode)?\.?\s*)?\d+\s*[.:|\u2013-]\s*")


@dataclass(frozen=True)
class Part:
    series: str
    index: int
    total: int | None


@dataclass(frozen=True)
class Grouped:
    key: str
    index: int
    total: int | None


def parse_part(title: str) -> Part | None:
    for pattern in _PATTERNS:
        match = pattern.search(title)
        if match is None:
            continue
        raw = match["index"].lower()
        index = _WORDS.get(raw) or int(raw)
        total = int(match["total"]) if "total" in pattern.groupindex else None
        if not 1 <= index <= (total or MAX_PARTS) or (total is not None and not 2 <= total <= MAX_PARTS):
            continue
        # What's before the marker names the series; what's after often names the part.
        series = (
            title[: match.start()] if re.search(r"\w{3}", title[: match.start()]) else title[match.end() :]
        )
        series = _EPISODE_NUMBER.sub("", series.casefold())
        return Part(" ".join(re.findall(r"\w+", series)), index, total)
    return None


type _Dated = tuple[dt.datetime, Part, str]


def _continues(run: list[_Dated], item: _Dated, *, consecutive: bool) -> bool:
    last_date, last_part, _ = run[-1]
    pub_date, part, _ = item
    if pub_date - last_date > MAX_GAP or part.total != last_part.total:
        return False
    if consecutive:
        return part.index == last_part.index + 1
    return part.index not in {p.index for _, p, _ in run}


def _runs(parts: Iterable[_Dated], *, consecutive: bool) -> list[list[_Dated]]:
    """Split parts into series, in publication order. Lone parts are dropped."""
    runs: list[list[_Dated]] = []
    for item in sorted(parts, key=lambda p: (p[0], p[1].index)):
        if runs and _continues(runs[-1], item, consecutive=consecutive):
            runs[-1].append(item)
        else:
            runs.append([item])
    return [run for run in runs if len(run) > 1]


def find_groups(episodes: Iterable[tuple[str, str, dt.datetime]]) -> dict[str, Grouped]:
    """From (id, title, publication date), the episodes that belong to a series."""
    left: dict[str, _Dated] = {}
    by_series: dict[str, list[_Dated]] = defaultdict(list)
    for episode_id, title, pub_date in episodes:
        if part := parse_part(title):
            left[episode_id] = (pub_date, part, episode_id)
            if part.series:
                by_series[part.series].append(left[episode_id])

    found: dict[str, Grouped] = {}

    def add(run: list[_Dated]) -> None:
        first_date, first_part, _ = run[0]
        key = f"{first_part.series}|{first_date.date()}"
        for _, part, episode_id in run:
            found[episode_id] = Grouped(key, part.index, part.total)
            del left[episode_id]

    for parts in by_series.values():
        for run in _runs(parts, consecutive=False):
            add(run)
    for run in _runs(left.values(), consecutive=True):
        add(run)
    return found
