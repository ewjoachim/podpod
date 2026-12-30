"""A podcast's page: which episodes count as new, and which are left out."""

import pytest
from playwright import sync_api

from . import listening


@pytest.fixture
def podcast(page: sync_api.Page) -> sync_api.Page:
    page.goto("/subscriptions")
    page.get_by_role("link", name="Tech").click()
    sync_api.expect(page.get_by_text("4 new")).to_be_visible()
    return page


def move_past(page: sync_api.Page, episodes: int) -> None:
    page.get_by_role("button", name="Move").click()
    group = page.get_by_role("dialog").get_by_role("group", name="Episodes")
    row = group.get_by_role("listitem").first.bounding_box()
    assert row
    group.evaluate("(el, top) => el.scrollTo({ top })", (4 - episodes) * row["height"])
    sync_api.expect(page.get_by_text(f"{4 - episodes} new · {episodes} older")).to_be_visible()
    page.get_by_role("button", name="Done", exact=True).click()


def test_moving_the_start_date(podcast: sync_api.Page) -> None:
    page = podcast
    move_past(page, 3)
    sync_api.expect(page.get_by_text("1 new · 3 older")).to_be_visible()
    listening.wait_for_stack(
        page,
        lambda stack: (
            [t for t in stack if t.startswith("Tech")] == ["Tech 4", "Tech 3", "Tech 2", "Tech 1"]
            and stack["Tech 3"]["section"] == "old"
        ),
    )
    move_past(page, 0)
    sync_api.expect(page.get_by_text("From the beginning")).to_be_visible()


@pytest.mark.parametrize(
    ("first", "last", "left"),
    [
        ("Tech 2", "Tech 3", ["Tech 1", "Tech 4"]),
        ("Tech 3", "Tech 2", ["Tech 1", "Tech 4"]),
        ("Tech 2", "All newer", ["Tech 1"]),
        ("Tech 2", "All older", ["Tech 3", "Tech 4"]),
    ],
)
def test_marking_several_as_played(podcast: sync_api.Page, first: str, last: str, left: list[str]) -> None:
    page = podcast
    listening.choose(page, first, "Mark several as played")
    page.get_by_role("button", name=last).click()
    sync_api.expect(page.get_by_text(f"{4 - len(left)} episodes marked as played")).to_be_visible()
    listening.wait_for_stack(page, lambda stack: [t for t in stack if t.startswith("Tech")] == left)
    sync_api.expect(page.get_by_text("Played", exact=True)).to_have_count(4 - len(left))
    page.get_by_role("button", name="Undo").click()
    listening.wait_for_stack(page, lambda stack: {"Tech 1", "Tech 2", "Tech 3", "Tech 4"} <= stack.keys())


def test_putting_a_played_episode_back(podcast: sync_api.Page) -> None:
    page = podcast
    pill = page.get_by_text("Played", exact=True)
    listening.choose(page, "Tech 2", "Mark as played")
    sync_api.expect(pill).to_be_visible()
    listening.wait_for_stack(page, lambda stack: "Tech 2" not in stack)
    listening.choose(page, "Tech 2", "Put back")
    sync_api.expect(pill).to_have_count(0)
    listening.wait_for_stack(page, lambda stack: "Tech 2" in stack)


def test_marking_several_can_be_cancelled(podcast: sync_api.Page) -> None:
    page = podcast
    listening.choose(page, "Tech 2", "Mark several as played")
    page.get_by_role("button", name="Cancel").click()
    listening.choose(page, "Tech 2", "Mark several as played")


def test_adding_a_podcast_from_its_address(page: sync_api.Page) -> None:
    page.goto("/subscriptions")
    page.get_by_role("link", name="Tech").click()
    page.get_by_role("link", name="Settings").click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Unsubscribe").click()
    sync_api.expect(page.get_by_role("link", name="Tech")).to_have_count(0)

    page.get_by_role("searchbox").fill("http://tech.test/feed.xml")
    page.keyboard.press("Enter")
    page.get_by_label("From the beginning").check()
    page.get_by_role("button", name="Add", exact=True).click()
    sync_api.expect(page.get_by_role("link", name="Tech")).to_contain_text("4 new")


def test_filtering_episodes_out(podcast: sync_api.Page) -> None:
    page = podcast
    page.get_by_role("link", name="Settings").click()
    page.get_by_label("Only titles with").fill("tech")
    page.get_by_label("Skip titles with").fill("Tech 2, 4")
    page.get_by_label("Shorter than").fill("90")
    page.get_by_label("Shorter than").blur()
    listening.wait_for_stack(
        page, lambda stack: [t for t in stack if t.startswith("Tech")] == ["Tech 1", "Tech 3"]
    )
    page.reload()
    sync_api.expect(page.get_by_label("Only titles with")).to_have_value("tech")
    sync_api.expect(page.get_by_label("Skip titles with")).to_have_value("Tech 2, 4")
    sync_api.expect(page.get_by_label("Shorter than")).to_have_value("90")
    page.get_by_role("link", name="Back").click()
    sync_api.expect(page.get_by_text("Filtered out")).to_have_count(2)
    sync_api.expect(page.get_by_text("2 new")).to_be_visible()
