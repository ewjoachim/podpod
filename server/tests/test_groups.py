import datetime as dt

import pytest
from podpod.feeds import groups

START = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


def group_titles(*titles: str | tuple[str, int]) -> list[list[str]]:
    """Groups found in titles published a day apart, or on the given day."""
    dated = [(t, day) if isinstance(t, str) else t for day, t in enumerate(titles)]
    found = groups.find_groups((t, t, START + dt.timedelta(days=day)) for t, day in dated)
    keys = dict.fromkeys(g.key for g in found.values())
    return [sorted((t for t in found if found[t].key == k), key=lambda t: found[t].index) for k in keys]


@pytest.mark.parametrize(
    ("title", "index", "total"),
    [
        ("La légende du phénix (1/2)", 1, 2),
        ("Le syndrome de la toile cirée 3/8 : S'écouter", 3, 8),
        ("Part Four: The Mirror", 4, None),
        ("Rome, partie 2", 2, None),
        ("Rome, épisode 2 sur 5", 2, 5),
    ],
)
def test_parse_part(title: str, index: int, total: int | None) -> None:
    part = groups.parse_part(title)
    assert part is not None and (part.index, part.total) == (index, total)


@pytest.mark.parametrize(
    "title", ["Open 24/7", "Remembering 12/25/1914", "Part of the plan", "Department 3", "#41: Jobs"]
)
def test_not_a_part(title: str) -> None:
    assert groups.parse_part(title) is None


def test_same_series_released_among_other_episodes() -> None:
    assert group_titles("Rome 1/3", "News", "Oslo 1/2", "Rome 2/3", "Oslo 2/2", "Rome 3/3") == [
        ["Rome 1/3", "Rome 2/3", "Rome 3/3"],
        ["Oslo 1/2", "Oslo 2/2"],
    ]


def test_numbered_episodes_whose_parts_have_their_own_titles() -> None:
    titles = ["733. Dickens: Greatest Writer (Part 1)", "734. Dickens: Christmas (Part 2)"]
    assert group_titles(*titles, "735. Something else") == [titles]


def test_parts_that_do_not_follow_are_left_alone() -> None:
    assert group_titles("Mystery, part 1", "Another one, part 3") == []
    assert group_titles(("Listener questions, part 1", 0), ("Listener questions, part 2", 200)) == []
    assert group_titles("9/11", "Something") == []


def test_rerun_is_a_separate_series() -> None:
    first, second = ["Border Part 1", "Border Part 2"], ["Border Part 1 (rerun)", "Border Part 2 (rerun)"]
    assert group_titles(*first, *second) == [first, second]
