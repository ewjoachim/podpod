"""Changing the order of the podcasts."""

import collections.abc

import pytest
from playwright import sync_api


@pytest.fixture
def shows(page: sync_api.Page) -> sync_api.Locator:
    page.goto("/subscriptions")
    shows = page.locator(".shows li")
    sync_api.expect(shows).to_have_count(3)
    return shows


def names(shows: sync_api.Locator) -> list[str]:
    return shows.locator(".show-name").all_inner_texts()


def drag_with_mouse(page: sync_api.Page, x: float, ys: list[float]) -> None:
    page.mouse.move(x, ys[0])
    page.mouse.down()
    for y in ys[1:]:
        page.mouse.move(x, y)
        page.wait_for_timeout(30)
    page.mouse.up()


def drag_with_finger(page: sync_api.Page, x: float, ys: list[float]) -> None:
    device = page.context.new_cdp_session(page)
    device.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": ys[0]}]})
    for y in ys[1:]:
        device.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]})
        page.wait_for_timeout(30)
    device.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


@pytest.mark.parametrize("past_the_end", [-10, 150])
@pytest.mark.parametrize("drag", [drag_with_mouse, drag_with_finger])
def test_dragging_the_first_podcast_to_the_end(
    page: sync_api.Page,
    shows: sync_api.Locator,
    drag: collections.abc.Callable[[sync_api.Page, float, list[float]], None],
    past_the_end: int,
) -> None:
    before = names(shows)
    start = shows.first.get_by_role("button").bounding_box()
    end = shows.last.bounding_box()
    assert start and end
    top, bottom = start["y"] + start["height"] / 2, end["y"] + end["height"] + past_the_end
    with page.expect_response("**/move"):
        drag(page, start["x"] + start["width"] / 2, [top + (bottom - top) * n / 20 for n in range(21)])
    page.reload()
    sync_api.expect(shows.locator(".show-name")).to_have_text([*before[1:], before[0]])


def test_moving_a_podcast_with_the_keyboard(page: sync_api.Page, shows: sync_api.Locator) -> None:
    before = names(shows)
    shows.first.get_by_role("button").focus()
    page.keyboard.press("Enter")
    with page.expect_response("**/move"):
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.reload()
    sync_api.expect(shows.locator(".show-name")).to_have_text([before[1], before[0], *before[2:]])


def test_order_goes_back_when_it_cannot_be_saved(page: sync_api.Page, shows: sync_api.Locator) -> None:
    before = names(shows)
    page.route("**/move", lambda route: route.abort())
    shows.first.get_by_role("button").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    sync_api.expect(page.get_by_text("No connection.")).to_be_visible()
    sync_api.expect(shows.locator(".show-name")).to_have_text(before)


@pytest.mark.browser_context_args(is_mobile=True, has_touch=True)
def test_reordering_on_a_phone(page: sync_api.Page, shows: sync_api.Locator) -> None:
    handle = shows.first.get_by_label("Move Tech")
    sync_api.expect(handle).to_be_hidden()
    page.get_by_role("button", name="Reorder").tap()
    sync_api.expect(handle).to_be_visible()
    page.get_by_role("button", name="Done").tap()
    sync_api.expect(handle).to_be_hidden()


def test_handles_show_under_the_mouse(page: sync_api.Page, shows: sync_api.Locator) -> None:
    handle = shows.first.get_by_label("Move Tech")
    sync_api.expect(page.get_by_role("button", name="Reorder")).to_have_count(0)
    sync_api.expect(handle).to_have_css("opacity", "0")
    shows.first.hover()
    sync_api.expect(handle).to_have_css("opacity", "1")
