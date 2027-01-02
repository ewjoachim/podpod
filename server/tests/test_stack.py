"""The ordering rules of podpod.stack, starting with a few worked examples."""

import dataclasses
import datetime as dt
import random

import pytest
from podpod import stack

PIVOT = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)
NOON = dt.datetime(2026, 12, 1, 12, tzinfo=dt.UTC)


class World:
    """Tech, Story, Science, History, ranked in that order. T1 is new, t9 is old."""

    def __init__(self, story: int = 8) -> None:
        self.shows = {
            "t": stack.StackShow(id="t", rank="1", pivot_at=PIVOT),
            "s": stack.StackShow(id="s", rank="2"),
            "c": stack.StackShow(id="c", rank="3", pivot_at=PIVOT),
            "h": stack.StackShow(id="h", rank="4", pivot_at=PIVOT),
        }
        self.episodes: dict[str, stack.StackEpisode] = {}
        self.clock = NOON
        self.add("T1", "T2", "C1", "C2", *(f"S{n}" for n in range(1, story + 1)))
        self.add(*(f"{show}{n}" for show in "tch" for n in (7, 8, 9)))

    def add(self, *names: str, **fields) -> None:
        for name in names:
            date = PIVOT + dt.timedelta(days=int(name[1:]) - (0 if name[0].isupper() else 100))
            show = name[0].lower()
            self.episodes[name] = stack.StackEpisode(id=name, show_id=show, pub_date=date, **fields)

    def update(self, name: str, **fields) -> None:
        self.episodes[name] = dataclasses.replace(self.episodes[name], **fields)

    def play(self, *names: str, seconds: float = 60) -> None:
        for name in names:
            self.clock += dt.timedelta(hours=1)
            self.update(name, listened_s=seconds, last_played_at=self.clock)

    def finish(self, *names: str) -> None:
        for name in names:
            self.play(name)
            self.update(name, status="played", completed_at=self.clock)

    def play_next(self, *names: str) -> None:
        for name in names:
            self.clock += dt.timedelta(hours=1)
            self.update(name, play_next_at=self.clock)

    def drain_new(self) -> None:
        self.finish(*sorted(n for n in self.episodes if n[0].isupper()))

    def stack(self) -> str:
        return " ".join(name for name, _ in stack.build_stack(self.shows.values(), self.episodes.values()))


OLD = "t9 c9 h9 t8 c8 h8 t7 c7 h7"


def test_nothing_played() -> None:
    assert World().stack() == f"T1 T2 S1 S2 S3 S4 S5 S6 S7 S8 C1 C2 {OLD}"


def test_new_episode_of_a_higher_ranked_show_waits() -> None:
    w = World()
    w.finish("T1", "T2", "S1", "S2", "S3", "S4", "S5")
    w.add("T3")
    assert w.stack().startswith("S6 S7 S8 T3 C1 C2 ")


def test_filtered_episodes_only_play_when_picked() -> None:
    w = World()
    for name in ("T1", "C1", "c9"):
        w.update(name, left_out=True)
    assert w.stack() == "T2 S1 S2 S3 S4 S5 S6 S7 S8 C2 t9 c8 h9 t8 c7 h8 t7 h7"
    w.play("C1")
    assert w.stack().startswith("C1 C2 T2 S1 ")
    w.finish("C1")
    w.play_next("T1")
    assert w.stack().startswith("T1 T2 ")


def test_picking_another_show_mid_episode() -> None:
    w = World()
    w.finish("T1", "T2", "S1", "S2", "S3", "S4", "S5")
    w.add("T3")
    w.play("S6", "C1")
    assert w.stack().startswith("C1 C2 S6 S7 S8 T3 ")
    w.finish("C1", "C2")
    assert w.stack().startswith("S6 S7 S8 T3 ")


def test_old_episodes_take_turns_and_new_ones_go_next() -> None:
    w = World()
    w.drain_new()
    w.finish("h7", "c7", "t7")
    w.play("t9")
    assert w.stack() == "t9 h9 c9 t8 h8 c8"
    w.add("C3")
    assert w.stack() == "t9 C3 h9 c9 t8 h8 c8"
    w.finish("t9", "C3")
    assert w.stack() == "h9 t8 c9 h8 c8"


def test_sampled_shows_come_by_rank_after_the_last_one() -> None:
    w = World(story=2)
    w.play("h9", "C1", "T1")
    assert w.stack() == "T1 T2 C1 C2 h9 S1 S2 c9 h8 t9 c8 h7 t8 c7 t7"


def test_marking_a_sample_as_played_goes_back_to_the_previous_show() -> None:
    w = World(story=2)
    w.finish("S1")
    w.play("C1")
    assert w.stack().startswith("C1 C2 T1 T2 S2 ")
    w.update("C1", status="played")
    assert w.stack().startswith("S2 T1 T2 C2 ")


def test_play_next_waits_for_the_current_episode_then_switches_show() -> None:
    w = World(story=2)
    w.play("S1")
    w.play_next("C2")
    assert w.stack().startswith("S1 C2 C1 T1 T2 S2 ")
    w.finish("S1", "C2")
    assert w.stack().startswith("C1 T1 T2 S2 ")


def test_play_next_keeps_the_order_asked() -> None:
    w = World(story=2)
    w.play("S1")
    w.play_next("h7", "C1")
    assert w.stack().startswith("S1 h7 C1 C2 T1 T2 S2 ")
    w.update("h7", play_next_at=None)
    assert w.stack().startswith("S1 C1 C2 T1 T2 S2 ")


def test_a_mistap_changes_nothing() -> None:
    w = World()
    before = w.stack()
    w.play("C2", seconds=5)
    assert w.stack() == before


def test_group_plays_in_part_order_before_anything_else() -> None:
    w = World(story=1)
    for part, name in enumerate(["T5", "T3", "T7"], start=1):
        w.add(name, group_key="series", part_index=part)
    w.add("T4", "T6")
    assert w.stack().startswith("T1 T2 T5 T3 T7 T4 T6 S1 ")
    w.play("T1")
    w.finish("T5")
    assert w.stack().startswith("T3 T7 T1 T2 T4 T6 S1 ")


def test_group_across_the_pivot_is_new() -> None:
    w = World(story=1)
    w.update("t9", group_key="g", part_index=1)
    w.add("T3", group_key="g", part_index=2)
    assert w.stack().startswith("t9 T3 T1 T2 S1 ")


def test_starting_an_old_episode_uses_its_shows_turn() -> None:
    w = World()
    w.drain_new()
    assert w.stack() == "h9 c9 t9 h8 c8 t8 h7 c7 t7"
    w.play("h9")
    assert w.stack() == "h9 c9 t9 h8 c8 t8 h7 c7 t7"
    w.play_next("c7")
    assert w.stack() == "h9 c7 t9 h8 c9 t8 h7 c8 t7"


def test_old_group_is_one_turn_and_is_not_split_by_a_new_episode() -> None:
    w = World()
    w.drain_new()
    w.update("t8", group_key="g", part_index=1)
    w.update("t9", group_key="g", part_index=2)
    assert w.stack() == "h9 c9 t8 t9 h8 c8 t7 h7 c7"
    w.finish("t8")
    w.add("C3")
    assert w.stack().startswith("t9 C3 ")


def test_series_continues_after_what_was_asked_to_play_next() -> None:
    w = World()
    w.drain_new()
    for part, name in enumerate(["h7", "h8", "h9"], start=1):
        w.update(name, group_key="g", part_index=part)
    w.finish("h7")
    w.play("h8")
    w.play_next("c9")
    assert w.stack() == "h8 c9 h9 t9 c8 t8 c7 t7"
    w.finish("h8")
    w.play("c9")
    w.play_next("c7")
    assert w.stack() == "c9 c7 h9 t9 c8 t8 t7"
    w.finish("c9", "c7")
    assert w.stack().startswith("h9 t9 ")


def test_series_waits_when_another_show_was_picked() -> None:
    w = World()
    w.drain_new()
    w.update("h8", group_key="g", part_index=1)
    w.update("h9", group_key="g", part_index=2)
    w.finish("h8", "c9")
    assert w.stack().startswith("t9 h9 ")


def test_show_order_keeps_series_together() -> None:
    w = World()
    w.add("t1", "t3", group_key="g")
    w.add("t2", "T4")
    w.update("t1", part_index=1, status="played")
    w.update("t3", part_index=2)
    w.update("t9", group_key="h", part_index=1)
    w.add("T3", group_key="h", part_index=2)
    tech = [e for e in w.episodes.values() if e.show_id == "t"]
    order = stack.show_order(tech, PIVOT)
    assert " ".join(name for name, _ in order) == "t9 T3 T1 T2 T4 t8 t7 t1 t3 t2"
    assert [name for name, side in order if side == "new"] == ["t9", "T3", "T1", "T2", "T4"]


@pytest.mark.parametrize("seed", range(30))
def test_the_list_is_what_really_plays(seed: int) -> None:
    """Playing the first episode to its end leaves the rest of the list as announced.

    Only for the new side: old-side turns are re-dealt after each episode.
    """
    rng = random.Random(seed)
    w = World()
    for name in ("S3", "S4", "S5", "h7", "h8"):
        w.update(name, group_key=name[0], part_index=int(name[1]))
    names = list(w.episodes)
    w.play(*rng.sample(names, 3))
    w.finish(*rng.sample(names, 3))
    w.play_next(*rng.sample(names, seed % 4))
    while True:
        plan = stack.build_stack(w.shows.values(), w.episodes.values())
        if not plan or plan[0][1] == "old":
            break
        w.finish(plan[0][0])
        after = [
            n for n, section in stack.build_stack(w.shows.values(), w.episodes.values()) if section != "old"
        ]
        assert after == [n for n, section in plan[1:] if section != "old"]
