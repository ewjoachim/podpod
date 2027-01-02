"""What the tests do with the page and the server."""

import re
import time
from typing import Any

from playwright import sync_api


def titles(page: sync_api.Page) -> sync_api.Locator:
    """In listening order."""
    return page.locator("ul.episodes .episode .title")


def choose(page: sync_api.Page, title: str, action: str) -> None:
    """Pick an action in an episode's menu."""
    page.locator("ul.episodes").get_by_role("button", name=f"More: {title}", exact=True).click()
    page.get_by_role("menuitem", name=action, exact=True).click()


def player(page: sync_api.Page) -> sync_api.Locator:
    return page.get_by_role("region", name="Player")


def open_player(page: sync_api.Page) -> sync_api.Locator:
    """What the bar at the bottom of a phone opens."""
    player(page).locator(".open").click()
    return page.get_by_role("dialog", name="Player")


def play(page: sync_api.Page, title: str) -> None:
    if titles(page).first.inner_text() == title:
        player(page).get_by_role("button", name=f"Play {title}", exact=True).click()
    else:
        choose(page, title, "Play now")
    wait_for_position(page, 0.5)


def wait_for_position(page: sync_api.Page, seconds: float) -> None:
    page.wait_for_function(
        "s => { const a = document.querySelector('audio'); return !a.paused && a.currentTime > s }",
        arg=seconds,
    )


def seek(page: sync_api.Page, seconds: float) -> None:
    page.evaluate("s => { document.querySelector('audio').currentTime = s }", seconds)


def audio(page: sync_api.Page, prop: str) -> Any:
    return page.evaluate("p => document.querySelector('audio')[p]", prop)


def saved_stack(page: sync_api.Page) -> dict[str, dict]:
    items = page.request.get("/api/stack").json()["items"]
    return {item["title"]: item for item in items}


def wait_for_stack(page: sync_api.Page, condition: Any) -> dict[str, dict]:
    """Poll the server's stack until ``condition`` is true for it."""
    deadline = time.monotonic() + 10
    while not condition(stack := saved_stack(page)):
        assert time.monotonic() < deadline, stack
        page.wait_for_timeout(100)
    return stack


def expect_order(page: sync_api.Page, *expected: str) -> None:
    """The first episodes in the list."""
    for i, title in enumerate(expected):
        sync_api.expect(titles(page).nth(i)).to_contain_text(re.compile(rf"{title}\b"))


def open_page(page: sync_api.Page, title: str) -> None:
    page.locator("ul.episodes").get_by_role("link", name=title).click()
    sync_api.expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()
