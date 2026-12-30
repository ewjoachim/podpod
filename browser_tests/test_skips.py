"""Setting up a podcast's skipped start and end by ear."""

import pytest
from playwright import sync_api

from . import listening


@pytest.fixture
def skips(page: sync_api.Page) -> sync_api.Page:
    show = listening.saved_stack(page)["Tech 1"]["subscription_id"]
    page.goto(f"/subscriptions/{show}/settings")
    page.get_by_role("link", name="Try skips").click()
    sync_api.expect(page.get_by_role("button", name="Play Tech")).to_have_count(3)
    return page


def positions(page: sync_api.Page) -> dict[str, float]:
    """Where the episodes that are playing are."""
    return page.evaluate("""Object.fromEntries([...document.querySelectorAll('.skip')]
        .map((card) => [card.querySelector('strong').innerText, card.querySelector('audio')])
        .filter(([, audio]) => !audio.paused)
        .map(([title, audio]) => [title, audio.currentTime]))""")


def expect_skips(page: sync_api.Page, start: int, end: int) -> None:
    def saved(stack: dict[str, dict]) -> bool:
        return (stack["Tech 1"]["trim_start_s"], stack["Tech 1"]["trim_end_s"]) == (start, end)

    listening.wait_for_stack(page, saved)


def test_start(skips: sync_api.Page) -> None:
    page = skips
    page.get_by_role("button", name="Add 5 s").click(click_count=2)
    expect_skips(page, 10, 0)
    page.get_by_role("button", name="Play Tech 4").click()
    sync_api.expect(page.get_by_role("button", name="Pause Tech 4")).to_be_visible()
    assert 10 <= positions(page)["Tech 4"] < 15

    page.get_by_role("button", name="Play Tech 3").click()
    sync_api.expect(page.get_by_role("button", name="Pause Tech 3")).to_be_visible()
    assert list(positions(page)) == ["Tech 3"]

    page.get_by_role("slider", name="Position in Tech 3").fill("20")
    page.get_by_role("button", name="Pause Tech 3").click()
    page.get_by_role("button", name="Cut here").click()
    sync_api.expect(page.get_by_role("status")).to_have_text("20s")
    expect_skips(page, 20, 0)


def test_end_stops_at_the_cut(skips: sync_api.Page) -> None:
    page = skips
    page.get_by_role("button", name="End", exact=True).click()
    page.get_by_role("button", name="Add 5 s").click()
    page.get_by_role("button", name="Play Tech 4").click()
    sync_api.expect(page.get_by_role("button", name="Pause Tech 4")).to_be_visible()
    assert 40 <= positions(page)["Tech 4"] < 45
    sync_api.expect(page.get_by_role("button", name="Play Tech 4")).to_be_visible()
    expect_skips(page, 0, 5)
