"""The app speaks the browser's language."""

import pytest
from playwright import sync_api


@pytest.mark.browser_context_args(locale="fr-FR")
def test_french(page: sync_api.Page) -> None:
    page.goto("/")
    sync_api.expect(page.get_by_role("heading", name="File d\u2019attente")).to_be_visible()
    assert page.locator("html").get_attribute("lang") == "fr"
    page.goto("/subscriptions")
    page.get_by_role("link", name="Tech").click()
    page.locator("ul.episodes").get_by_role("button", name="Plus : Tech 1", exact=True).click()
    page.get_by_role("menuitem", name="Marquer plusieurs épisodes").click()
    page.locator("ul.episodes").get_by_role("button", name="Tech 1").click()
    sync_api.expect(page.get_by_text("1 épisode marqué comme écouté")).to_be_visible()
    page.goto("/podcast?url=http://tech.test/feed.xml&name=Tech")
    sync_api.expect(page.get_by_text("Histoire de la musique")).to_be_visible()
    page.goto("/subscriptions")
    page.get_by_role("searchbox").fill("http://history.test/missing")
    page.keyboard.press("Enter")
    sync_api.expect(page.get_by_text("Impossible d\u2019ouvrir le flux : HTTP 404")).to_be_visible()


@pytest.mark.browser_context_args(locale="de-DE")
def test_other_languages_get_english(page: sync_api.Page) -> None:
    page.goto("/")
    sync_api.expect(page.get_by_role("heading", name="Queue")).to_be_visible()
