"""A podcast's page: what it follows, its backlog, and what is left out."""

import pytest
from playwright import sync_api

from . import listening


@pytest.fixture
def podcast(page: sync_api.Page) -> sync_api.Page:
    page.goto("/subscriptions")
    page.get_by_role("link", name="Tech").click()
    sync_api.expect(page.get_by_text("4 to play")).to_be_visible()
    return page


def subscribe(page: sync_api.Page, show: str) -> None:
    """Subscribe to one more podcast, and open its page."""
    page.goto("/subscriptions")
    body = {"url": f"http://{show}.test/feed.xml"}
    headers = {"Origin": page.url.removesuffix("/subscriptions")}
    page.request.post("/api/subscriptions", data=body, headers=headers)
    page.reload()
    page.get_by_role("link", name=show.title()).click()


def part(page: sync_api.Page, title: str) -> sync_api.Locator:
    """The episodes under a heading."""
    return page.locator(f".heading:has(h2:text-is('{title}')) ~ ul").first.locator(".ellipsis:first-child")


def test_following_from_an_episode(podcast: sync_api.Page) -> None:
    page = podcast
    sync_api.expect(page.get_by_role("heading", name="Backlog")).to_have_count(0)
    listening.choose(page, "Tech 4", "Follow from here")
    sync_api.expect(part(page, "Following")).to_have_text(["Tech 4"])
    sync_api.expect(part(page, "Backlog")).to_have_text(["Tech 3", "Tech 2", "Tech 1"])
    listening.wait_for_stack(
        page,
        lambda stack: (
            [t for t in stack if t.startswith("Tech")] == ["Tech 4", "Tech 3", "Tech 2", "Tech 1"]
            and stack["Tech 3"]["section"] == "old"
        ),
    )
    listening.choose(page, "Tech 2", "Follow from here")
    sync_api.expect(part(page, "Following")).to_have_text(["Tech 4", "Tech 3", "Tech 2"])
    sync_api.expect(part(page, "Backlog")).to_have_text(["Tech 1"])


def test_series_stay_together(page: sync_api.Page) -> None:
    subscribe(page, "history")
    sync_api.expect(page.get_by_text("New episodes will appear here")).to_be_visible()
    sync_api.expect(part(page, "Backlog")).to_have_text(["Paris", "Rome 1/2", "Rome 2/2", "Oslo"])
    sync_api.expect(page.locator(".pill")).to_have_text(["1/2", "2/2"])
    listening.choose(page, "Rome 1/2", "Mark several as played")
    page.get_by_role("button", name="All newer").click()
    sync_api.expect(page.locator(".pill")).to_have_text(["Played", "Played", "2/2"])
    listening.choose(page, "Rome 2/2", "Mark several as played")
    page.get_by_role("button", name="All older").click()
    sync_api.expect(page.locator(".pill")).to_have_text(["Played"] * 4)
    sync_api.expect(page.get_by_text("0 to play")).to_have_count(2)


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
    page.get_by_role("button", name="More: Tech 2").click()
    sync_api.expect(page.get_by_role("menu")).to_have_css("opacity", "1")
    page.keyboard.press("Escape")
    listening.choose(page, "Tech 2", "Put back")
    sync_api.expect(pill).to_have_count(0)
    listening.wait_for_stack(page, lambda stack: "Tech 2" in stack)


def test_marking_several_while_the_list_reloads(podcast: sync_api.Page) -> None:
    page = podcast
    held: list[sync_api.Route] = []
    page.route("**/api/subscriptions/*/episodes", held.append)
    with page.expect_request("**/api/subscriptions/*/episodes"):
        listening.choose(page, "Tech 4", "Mark as played")
    listening.choose(page, "Tech 3", "Mark several as played")
    with page.expect_response("**/api/subscriptions/*/episodes"):
        held.pop().continue_()
    sync_api.expect(page.get_by_text("Played", exact=True)).to_have_count(1)
    page.get_by_role("button", name="All older").click()
    sync_api.expect(page.get_by_text("3 episodes marked as played")).to_be_visible()


def test_playing_a_played_episode_next(podcast: sync_api.Page) -> None:
    page = podcast
    listening.choose(page, "Tech 3", "Mark as played")
    listening.wait_for_stack(page, lambda stack: "Tech 3" not in stack)
    listening.choose(page, "Tech 3", "Play next")
    listening.wait_for_stack(page, lambda stack: stack.get("Tech 3", {}).get("section") == "next")
    sync_api.expect(page.get_by_text("Played", exact=True)).to_have_count(0)


def test_marking_several_can_be_cancelled(podcast: sync_api.Page) -> None:
    page = podcast
    listening.choose(page, "Tech 2", "Mark several as played")
    page.get_by_role("button", name="Cancel").click()
    listening.choose(page, "Tech 2", "Mark several as played")


def test_making_a_series(podcast: sync_api.Page) -> None:
    page = podcast
    backlog = part(page, "Backlog")

    def in_stack(*expected: str) -> None:
        listening.wait_for_stack(
            page, lambda stack: [t for t in stack if t.startswith("Tech")] == list(expected)
        )

    listening.choose(page, "Tech 4", "Follow from here")
    in_stack("Tech 4", "Tech 3", "Tech 2", "Tech 1")
    sync_api.expect(backlog).to_have_text(["Tech 3", "Tech 2", "Tech 1"])
    listening.choose(page, "Tech 1", "Make a series")
    page.get_by_role("button", name="Tech 3").click()
    sync_api.expect(backlog).to_have_text(["Tech 1", "Tech 2", "Tech 3"])
    for pill in ("1/3", "2/3", "3/3"):
        sync_api.expect(page.get_by_text(pill, exact=True)).to_be_visible()
    in_stack("Tech 4", "Tech 1", "Tech 2", "Tech 3")

    listening.choose(page, "Tech 2", "Not a series")
    sync_api.expect(backlog).to_have_text(["Tech 3", "Tech 2", "Tech 1"])
    sync_api.expect(page.get_by_text("1/3", exact=True)).to_have_count(0)
    in_stack("Tech 4", "Tech 3", "Tech 2", "Tech 1")


def test_adding_a_podcast_from_its_address(page: sync_api.Page) -> None:
    page.goto("/subscriptions")
    page.get_by_role("link", name="Tech").click()
    page.get_by_role("link", name="Settings").click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Unsubscribe").click()
    sync_api.expect(page.get_by_role("link", name="Tech")).to_have_count(0)

    page.get_by_role("searchbox").fill("http://tech.test/feed.xml")
    page.keyboard.press("Enter")
    page.get_by_label("Follow from the beginning").check()
    page.get_by_role("button", name="Add", exact=True).click()
    sync_api.expect(page.get_by_role("link", name="Tech")).to_contain_text("4 following · 0 in backlog")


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
    sync_api.expect(page.get_by_text("2 to play")).to_be_visible()


def test_episode_page(page: sync_api.Page) -> None:
    page.goto("/")
    listening.open_page(page, "Tech 3")
    link = page.get_by_role("link", name="episode", exact=True)
    sync_api.expect(link).to_have_attribute("href", "http://notes.test/")
    page.get_by_role("main").get_by_role("button", name="Play next").click()
    listening.wait_for_stack(page, lambda stack: stack["Tech 3"]["section"] == "next")
    page.get_by_role("button", name="Mark as played").click()
    sync_api.expect(page.get_by_text("Played", exact=True)).to_be_visible()
    page.get_by_role("button", name="Put back").click()
    sync_api.expect(page.get_by_role("button", name="Mark as played")).to_be_visible()
    page.get_by_role("link", name="Tech", exact=True).click()
    sync_api.expect(page.get_by_role("heading", name="Following")).to_be_visible()
    page.go_back()
    page.get_by_role("button", name="Back", exact=True).click()
    sync_api.expect(page.get_by_role("heading", name="Up next")).to_be_visible()
    listening.choose(page, "Story 1", "Go to podcast")
    sync_api.expect(page.get_by_role("heading", name="Story")).to_be_visible()


def test_coming_back_to_the_same_place(podcast: sync_api.Page) -> None:
    page = podcast
    page.set_viewport_size({"width": 390, "height": 160})
    page.evaluate("scrollTo(0, 120)")
    listening.choose(page, "Tech 2", "Details")
    page.get_by_role("button", name="Back", exact=True).click()
    page.wait_for_function("scrollY >= 100")


def test_showing_the_oldest_first(page: sync_api.Page) -> None:
    subscribe(page, "history")
    listening.choose(page, "Paris", "Follow from here")
    sync_api.expect(part(page, "Following")).to_have_text(["Paris"])
    before = list(listening.saved_stack(page))
    page.get_by_role("button", name="Show oldest first").click()
    titles = page.locator("ul.episodes .title")
    sync_api.expect(titles).to_have_text(["Paris", "Rome 1/2", "Oslo", "Rome 2/2"])
    listening.choose(page, "Oslo", "Mark several as played")
    page.get_by_role("button", name="All older").click()
    sync_api.expect(page.locator(".pill")).to_have_text(["Played", "Played", "2/2"])
    page.get_by_role("button", name="Undo").click()
    page.get_by_role("button", name="Show newest first").click()
    sync_api.expect(titles).to_have_text(["Paris", "Rome 1/2", "Rome 2/2", "Oslo"])
    listening.wait_for_stack(page, lambda stack: list(stack) == before)


def test_details_before_and_after_adding(page: sync_api.Page) -> None:
    found = [
        {
            "title": "History",
            "author": "Someone",
            "artwork_url": None,
            "feed_url": "http://history.test/feed.xml",
        }
    ]
    page.route("**/api/search?*", lambda route: route.fulfill(json=found))
    page.route("**/api/search/creator?*", lambda route: route.fulfill(json=found))
    page.goto("/subscriptions")
    page.get_by_role("searchbox").fill("history")
    page.keyboard.press("Enter")
    page.get_by_role("link", name="History").click()
    sync_api.expect(page.get_by_role("heading", name="Latest episodes")).to_be_visible()
    sync_api.expect(page.get_by_text("Paris")).to_be_visible()
    sync_api.expect(page.get_by_text("Music History")).to_be_visible()
    page.get_by_role("link", name="Someone").click()
    page.get_by_role("link", name="History").click()
    page.get_by_role("button", name="Add", exact=True).click()

    page.get_by_role("link", name="History").click()
    page.get_by_role("link", name="Show more").click()
    sync_api.expect(page.get_by_role("heading", name="Latest episodes")).to_have_count(0)
    page.get_by_role("link", name="Go to episodes").click()
    sync_api.expect(page.get_by_role("heading", name="Following")).to_be_visible()


def test_an_address_without_a_podcast(page: sync_api.Page) -> None:
    page.goto("/subscriptions")
    page.get_by_role("searchbox").fill("http://history.test/missing")
    page.keyboard.press("Enter")
    sync_api.expect(page.get_by_text("Couldn't fetch the feed: HTTP 404")).to_be_visible()


def test_title_stays_at_the_top(page: sync_api.Page) -> None:
    found = [
        {"title": f"Show {n}", "author": "Someone", "artwork_url": None, "feed_url": f"http://{n}.test/"}
        for n in range(30)
    ]
    page.route("**/api/search/creator?*", lambda route: route.fulfill(json=found))
    page.goto("/creator?name=Someone&url=http://1.test/")
    page.get_by_role("link", name="Show 29").scroll_into_view_if_needed()
    assert page.evaluate("scrollY") > 200
    sync_api.expect(page.get_by_role("heading", name="Someone")).to_be_in_viewport(ratio=1)


def test_part_titles_stay_at_the_top(podcast: sync_api.Page) -> None:
    page = podcast
    listening.choose(page, "Tech 3", "Follow from here")
    sync_api.expect(part(page, "Following")).to_have_text(["Tech 4", "Tech 3"])
    page.set_viewport_size({"width": 390, "height": 160})
    following, backlog = (page.get_by_role("heading", name=name) for name in ("Following", "Backlog"))
    page.get_by_role("link", name="Tech 3").evaluate("e => scrollBy(0, e.getBoundingClientRect().top - 60)")
    sync_api.expect(following).to_be_in_viewport(ratio=1)
    page.get_by_role("link", name="Tech 1").evaluate("e => scrollBy(0, e.getBoundingClientRect().top - 60)")
    sync_api.expect(backlog).to_be_in_viewport(ratio=1)
    sync_api.expect(following).not_to_be_in_viewport()
