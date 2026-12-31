"""The layout of a wide screen: the player beside every page."""

import pytest
from playwright import sync_api

from . import listening


@pytest.fixture
def desktop(page: sync_api.Page) -> sync_api.Page:
    page.set_viewport_size({"width": 1280, "height": 832})
    page.goto("/")
    return page


def test_queue_and_player(desktop: sync_api.Page) -> None:
    page = desktop
    listening.player(page).get_by_role("button", name="Play Tech 1").click()
    listening.wait_for_position(page, 0.5)
    page.get_by_text("Story 1", exact=True).hover()
    page.get_by_role("button", name="Play next: Story 1").click()
    listening.wait_for_stack(page, lambda stack: stack["Story 1"]["section"] == "next")
    page.get_by_role("link", name="Podcasts").click()
    sync_api.expect(listening.player(page)).to_contain_text("Tech 1")


def test_the_name_leads_home(desktop: sync_api.Page) -> None:
    page = desktop
    page.get_by_role("link", name="Podcasts").click()
    page.get_by_role("link", name="PodPod").click()
    sync_api.expect(page.get_by_role("heading", name="Up next")).to_be_visible()


def test_settings_beside_the_episodes(desktop: sync_api.Page) -> None:
    page = desktop
    page.get_by_role("link", name="Podcasts").click()
    page.locator(".shows a").first.click()
    settings = page.get_by_role("complementary").filter(has=page.get_by_role("heading", name="Settings"))
    settings.get_by_label("Speed").select_option("1.5")
    sync_api.expect(page.get_by_role("main")).to_contain_text("1.5")


@pytest.mark.parametrize("width", [390, 1000, 1280, 1920])
def test_menu_opens_under_its_button(page: sync_api.Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 832})
    page.goto("/subscriptions")
    page.locator(".shows a").first.click()
    button = page.locator("ul.episodes li").first.get_by_role("button")
    button.click()
    row, menu = button.bounding_box(), page.get_by_role("menu").bounding_box()
    assert row and menu
    assert menu["x"] + menu["width"] == pytest.approx(row["x"] + row["width"], abs=1)
    assert menu["y"] == pytest.approx(row["y"] + row["height"], abs=1)
