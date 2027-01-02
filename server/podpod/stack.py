"""The listening stack: what plays next, as a pure function.

Each show has a new side (from its pivot date on, oldest first) and an old side (before it, newest
first). In order:

1. The episode being listened to, those asked to play next, then the rest of the series I was in.
2. The show of the last of these: its unfinished episodes, then its new side.
3. Other shows with an unfinished episode, by rank, each followed by the rest of its new side.
4. The new side of the other shows, by rank.
5. The old sides, one item per show in turn, starting with the show not heard for the longest.

A multi-part series counts as one item.
"""

import collections
import collections.abc
import dataclasses
import datetime as dt
import itertools
from typing import Literal

STARTED_THRESHOLD_S = 30

Side = Literal["new", "old"]
Section = Literal["current", "next", "unfinished", "new", "old"]


@dataclasses.dataclass(frozen=True, kw_only=True)
class StackShow:
    id: str
    rank: str
    pivot_at: dt.datetime | None = None


@dataclasses.dataclass(frozen=True, kw_only=True)
class StackEpisode:
    id: str
    show_id: str
    pub_date: dt.datetime
    feed_index: int = 0
    itunes_episode: int | None = None
    part_index: int | None = None
    group_key: str | None = None
    listened_s: float = 0
    last_played_at: dt.datetime | None = None
    status: str | None = None
    completed_at: dt.datetime | None = None
    play_next_at: dt.datetime | None = None
    left_out: bool = False  # by the show's filters: only plays when picked by hand


def series_of(
    group_key: str | None, part_index: int | None, own_series: str | None
) -> tuple[str | None, int | None]:
    """An episode's series and its place there: what the user chose, or else what its title says.

    A series made by hand has no numbers: it plays from the oldest.
    """
    if own_series is None:
        return group_key, part_index
    return (f"own:{own_series}" if own_series else None), None


def side_of(pub_date: dt.datetime, pivot_at: dt.datetime | None) -> Side:
    return "new" if pivot_at is None or pub_date >= pivot_at else "old"


def _age_key(e: StackEpisode) -> tuple[dt.datetime, int, int, int]:
    """Sorts oldest first. Feeds list newest first, so a higher feed_index means older."""
    return (e.pub_date, e.itunes_episode or 0, e.part_index or 0, -e.feed_index)


def _part_key(e: StackEpisode) -> tuple[int, tuple[dt.datetime, int, int, int]]:
    return (e.part_index or 0, _age_key(e))


def _items(
    episodes: collections.abc.Iterable[StackEpisode],
) -> collections.abc.Collection[list[StackEpisode]]:
    """Each series, in no particular order, and each other episode on its own."""
    groups: dict[str, list[StackEpisode]] = collections.defaultdict(list)
    for e in episodes:
        groups[e.group_key or f"single:{e.id}"].append(e)
    return groups.values()


def _item_side(item: list[StackEpisode], pivot_at: dt.datetime | None) -> Side:
    return "new" if any(side_of(e.pub_date, pivot_at) == "new" for e in item) else "old"


def _sort_sides(new: list[list[StackEpisode]], old: list[list[StackEpisode]]) -> None:
    new.sort(key=lambda item: min(map(_age_key, item)))
    old.sort(key=lambda item: max(map(_age_key, item)), reverse=True)


def show_order(
    episodes: collections.abc.Iterable[StackEpisode], pivot_at: dt.datetime | None
) -> list[tuple[str, Side]]:
    """All the episode ids of one show, played or not, in listening order."""
    sides: dict[Side, list[list[StackEpisode]]] = {"new": [], "old": []}
    for item in _items(episodes):
        sides[_item_side(item, pivot_at)].append(sorted(item, key=_part_key))
    _sort_sides(**sides)
    return [(e.id, side) for side, items in sides.items() for item in items for e in item]


def _started(e: StackEpisode) -> bool:
    return e.last_played_at is not None and e.listened_s >= STARTED_THRESHOLD_S


def _recently_played(e: StackEpisode) -> dt.datetime:
    assert e.last_played_at is not None  # ruff: ignore[assert]
    return e.last_played_at


class _Show:
    """One show's episodes, split into what's unfinished and the items of each side."""

    def __init__(self, show: StackShow, episodes: list[StackEpisode]) -> None:
        self.id = show.id
        self.rank = show.rank
        self.unfinished = sorted(
            (e for e in episodes if e.status is None and _started(e)), key=_recently_played, reverse=True
        )
        self.last_completed_at = max((e.completed_at for e in episodes if e.completed_at), default=None)
        self.rest_of_group: dict[str, list[StackEpisode]] = {}
        self.new: list[list[StackEpisode]] = []
        self.old: list[list[StackEpisode]] = []
        for members in _items(episodes):
            left = sorted(
                (e for e in members if e.status is None and (_started(e) or not e.left_out)),
                key=_part_key,
            )
            self.rest_of_group |= {e.id: left for e in members}
            waiting = [e for e in left if not _started(e)]
            if waiting:
                (self.new if _item_side(members, show.pivot_at) == "new" else self.old).append(waiting)
        _sort_sides(self.new, self.old)

    def block(self, last_played: StackEpisode | None = None) -> collections.abc.Iterator[StackEpisode]:
        """Everything that plays while I'm on this show."""
        for e in ([last_played] if last_played else []) + self.unfinished:
            if e.status is None:
                yield e
            yield from self.rest_of_group[e.id]
        yield from itertools.chain.from_iterable(self.new)


def _rest_of_series(
    latest_first: collections.abc.Iterable[StackEpisode],
    rest_of_group: dict[str, list[StackEpisode]],
    over: collections.abc.Container[str],
) -> list[StackEpisode]:
    """What's left of the series I'm in. Episodes asked to play next don't take me out of it."""
    for e in latest_first:
        rest = [part for part in rest_of_group[e.id] if part.id not in over]
        if e.group_key and rest:
            return rest
        if not e.play_next_at:
            break
    return []


def build_stack(
    shows: collections.abc.Iterable[StackShow], episodes: collections.abc.Iterable[StackEpisode]
) -> list[tuple[str, Section]]:
    """Episode ids in listening order, each with the reason it's there."""
    by_show: dict[str, list[StackEpisode]] = collections.defaultdict(list)
    for e in episodes:
        by_show[e.show_id].append(e)
    ranked = sorted((_Show(s, by_show[s.id]) for s in shows), key=lambda s: s.rank)

    # Marking an episode as played by hand also takes back having picked its show.
    played = [
        e for s in ranked for e in by_show[s.id] if _started(e) and (e.status is None or e.completed_at)
    ]
    last_played = max(played, key=_recently_played, default=None)
    asked = sorted(
        (play_next_at, e.id, e)
        for s in ranked
        for e in by_show[s.id]
        if (play_next_at := e.play_next_at) and e.status is None and e is not last_played
    )
    play_next = [e for _, _, e in asked]
    # By the time the rest plays, these are over, and the last of them is the last one played.
    before_the_rest = [e for e in [last_played, *play_next] if e is not None]
    rest_of_series = _rest_of_series(
        [*reversed(play_next), *sorted(played, key=_recently_played, reverse=True)],
        {i: left for s in ranked for i, left in s.rest_of_group.items()},
        {e.id for e in before_the_rest},
    )
    before_the_rest += rest_of_series
    last = before_the_rest[-1] if before_the_rest else None
    over = {e.id for e in before_the_rest}
    heard = {e.show_id: i for i, e in enumerate(before_the_rest, 1)}
    for s in ranked:
        s.unfinished = [e for e in s.unfinished if e.id not in over]
        s.old = [item for item in s.old if any(e.id not in over for e in item)]

    def sections() -> collections.abc.Iterator[tuple[Section, collections.abc.Iterable[StackEpisode]]]:
        if last_played is not None and last_played.status is None:
            yield "current", [last_played]
        yield "next", play_next
        yield "current", rest_of_series
        others = [s for s in ranked if last is None or s.id != last.show_id]
        for s in ranked:
            if last is not None and s.id == last.show_id:
                yield "current", s.block(last)
        for s in others:
            if s.unfinished:
                yield "unfinished", s.block()
        for s in others:
            yield "new", itertools.chain.from_iterable(s.new)
        never = dt.datetime.min.replace(tzinfo=dt.UTC)
        turns = sorted(ranked, key=lambda s: (heard.get(s.id, 0), s.last_completed_at or never, s.rank))
        for turn in itertools.zip_longest(*(s.old for s in turns), fillvalue=()):
            yield "old", itertools.chain.from_iterable(turn)

    stack: dict[str, Section] = {}
    for section, items in sections():
        for e in items:
            stack.setdefault(e.id, section)
    return list(stack.items())
