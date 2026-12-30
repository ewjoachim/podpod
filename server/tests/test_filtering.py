import pytest
from podpod import filtering


@pytest.mark.parametrize(
    ("rules", "title", "duration_s", "left_out"),
    [
        ({}, "Anything", None, False),
        ({"only": ["Full show"]}, "Monday: FULL SHOW", 60, False),
        ({"only": ["Full show"]}, "Monday: the news", 60, True),
        ({"only": ["Intégrale", "Full show"]}, "L'integrale de lundi", 60, False),
        ({"skip": ["Best-of"]}, "Best-of 2026", 60, True),
        ({"skip": ["Best-of", "Rerun"]}, "Rerun: Monday", 60, True),
        ({"only": ["Full show"], "skip": ["Best-of"]}, "Full show", 60, False),
        ({"only": ["Full show"], "skip": ["Best-of"]}, "Full show (best-of)", 60, True),
        ({"min_duration_s": 600}, "Short", 599, True),
        ({"min_duration_s": 600}, "Just enough", 600, False),
        ({"max_duration_s": 600}, "Just enough", 600, False),
        ({"max_duration_s": 600}, "Long", 601, True),
        ({"min_duration_s": 600, "max_duration_s": 900}, "Unknown", None, False),
    ],
)
def test_leave_out(rules: dict, title: str, duration_s: int | None, left_out: bool) -> None:
    assert filtering.Filters(**rules).leave_out(title, duration_s) is left_out
