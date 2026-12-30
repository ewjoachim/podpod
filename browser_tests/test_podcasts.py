"""A podcast's page: which episodes count as new, and which are left out."""

import pytest
from playwright import sync_api

from . import listening


@pytest.fixture
def podcast(page: sync_api.Page) -> sync_api.Page:
    page.goto("/subscriptions")
    page.get_by_role("link", name="Tech").click()
    sync_api.expect(page.get_by_text("4 new, played downwards")).to_be_visible()
    return page


def move_past(page: sync_api.Page, episodes: int) -> None:
    page.get_by_role("button", name="Move").click()
    group = page.get_by_role("dialog").get_by_role("group", name="Episodes")
    row = group.get_by_role("listitem").first.bounding_box()
    assert row
    group.evaluate("(el, top) => el.scrollTo({ top })", episodes * row["height"])
    sync_api.expect(page.get_by_text(f"{episodes} older · {4 - episodes} new")).to_be_visible()
    page.get_by_role("button", name="Done", exact=True).click()


def test_moving_the_start_date(podcast: sync_api.Page) -> None:
    page = podcast
    move_past(page, 3)
    sync_api.expect(page.get_by_text("3 older, played upwards")).to_be_visible()
    listening.wait_for_stack(
        page,
        lambda stack: (
            [t for t in stack if t.startswith("Tech")] == ["Tech 4", "Tech 3", "Tech 2", "Tech 1"]
            and stack["Tech 3"]["section"] == "old"
        ),
    )
    move_past(page, 0)
    sync_api.expect(page.get_by_text("New from the beginning")).to_be_visible()


def test_leaving_out_older_episodes(podcast: sync_api.Page) -> None:
    page = podcast
    move_past(page, 3)
    listening.choose(page, "Tech 2", "Nothing older than this")
    listening.wait_for_stack(page, lambda stack: "Tech 1" not in stack and "Tech 2" in stack)
    page.get_by_role("button", name="Show 1 more").click()
    sync_api.expect(page.get_by_text("1 left out")).to_be_visible()


def test_listened_since_an_episode(podcast: sync_api.Page) -> None:
    page = podcast
    listening.choose(page, "Tech 2", "Listened since this one")
    sync_api.expect(page.get_by_text("3 marked as played")).to_be_visible()
    listening.wait_for_stack(page, lambda stack: [t for t in stack if t.startswith("Tech")] == ["Tech 1"])
    page.get_by_role("button", name="Undo").click()
    listening.wait_for_stack(page, lambda stack: {"Tech 2", "Tech 3", "Tech 4"} <= stack.keys())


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
