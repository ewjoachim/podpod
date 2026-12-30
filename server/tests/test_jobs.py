import pytest
from podpod import jobs


@pytest.mark.parametrize(
    ("episodes", "expected"),
    [
        ([], []),
        ([("a", 60), ("b", 60)], ["a", "b"]),
        ([("a", 60), ("b", 61), ("c", 1)], ["a", "b"]),
        ([("a", 500), ("b", 1)], ["a"]),
        ([("unknown, so an hour", None), ("b", 1)], ["unknown, so an hour"]),
    ],
)
def test_first_hours_includes_the_episode_that_crosses_the_limit(
    episodes: list[tuple[str, int | None]], expected: list[str]
) -> None:
    assert jobs.first_hours(episodes, 120) == expected
