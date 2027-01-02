import datetime as dt
import time

from playwright import sync_api

from . import conftest, fakeapp, listening


def test_position_is_saved_and_resumed(page: sync_api.Page) -> None:
    page.goto("/")
    listening.play(page, "Science 1")
    assert page.evaluate("navigator.mediaSession.metadata.title") == "Science 1"
    sheet = listening.open_player(page)
    sheet.get_by_role("button", name="Forward 30 seconds").click()
    listening.wait_for_position(page, 30)
    sheet.get_by_role("button", name="Pause").click()
    listening.wait_for_stack(page, lambda stack: stack["Science 1"]["position_s"] > 30)

    page.reload()
    listening.play(page, "Science 1")
    # Less than 30: it goes back a little after a break.
    listening.wait_for_position(page, 20)


def test_next_episode_starts_by_itself(page: sync_api.Page) -> None:
    page.goto("/")
    listening.play(page, "Tech 1")
    listening.seek(page, fakeapp.EPISODE_S - 1)
    sync_api.expect(listening.player(page)).to_contain_text("Tech 2")
    listening.wait_for_position(page, 0.5)
    listening.wait_for_stack(page, lambda stack: "Tech 1" not in stack)
    listening.expect_order(page, "Tech 2", "Tech 3")


def mark_current_as_played(page: sync_api.Page) -> None:
    sheet = listening.open_player(page)
    sheet.get_by_role("button", name="Mark as played").click()
    sync_api.expect(sheet.get_by_role("link", name="Tech 2")).to_be_visible()
    sync_api.expect(sheet.get_by_text("Marked as played: Tech 1")).to_be_visible()
    sheet.get_by_role("button", name="Close").click()
    listening.expect_order(page, "Tech 2", "Tech 3")
    listening.wait_for_stack(page, lambda stack: "Tech 1" not in stack)


def test_marking_the_playing_episode_starts_the_next(page: sync_api.Page) -> None:
    page.goto("/")
    listening.play(page, "Tech 1")
    mark_current_as_played(page)
    sync_api.expect(listening.player(page).get_by_role("button", name="Pause Tech 2")).to_be_visible()
    listening.wait_for_position(page, 0.5)


def test_marking_a_paused_episode_starts_nothing(page: sync_api.Page) -> None:
    page.goto("/")
    listening.play(page, "Tech 1")
    listening.player(page).get_by_role("button", name="Pause Tech 1").click()
    mark_current_as_played(page)
    sync_api.expect(listening.player(page).get_by_role("button", name="Play Tech 2")).to_be_visible()
    assert listening.audio(page, "paused")


def test_player_on_every_page(page: sync_api.Page) -> None:
    page.goto("/")
    sync_api.expect(listening.player(page)).to_contain_text("Tech 1")
    page.get_by_role("link", name="Podcasts").click()
    sheet = listening.open_player(page)
    sheet.get_by_role("link", name="Details").click()
    sync_api.expect(sheet).to_be_hidden()
    sync_api.expect(page.get_by_role("heading", name="Tech 1", exact=True)).to_be_visible()
    listening.open_player(page)
    page.go_back()
    sync_api.expect(sheet).to_be_hidden()


def test_show_becomes_current_after_30_seconds(page: sync_api.Page, server: conftest.Server) -> None:
    episode = listening.saved_stack(page)["Science 1"]["episode_id"]
    at = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=2)).isoformat()
    page.request.patch(
        f"/api/episodes/{episode}/state",
        data={"at": at, "listened_s": 29, "position_s": 29},
        headers={"Origin": server.url},
    )
    page.goto("/")
    listening.expect_order(page, "Tech 1")
    listening.play(page, "Science 1")
    listening.expect_order(page, "Science 1", "Science 2")


def test_play_next_even_offline(page: sync_api.Page, context: sync_api.BrowserContext) -> None:
    page.goto("/")
    listening.play(page, "Tech 1")
    context.set_offline(True)
    listening.choose(page, "Science 3", "Play next")
    listening.expect_order(page, "Tech 1", "Science 3", "Tech 2")
    context.set_offline(False)
    listening.wait_for_stack(page, lambda stack: stack["Science 3"]["section"] == "next")
    listening.seek(page, fakeapp.EPISODE_S - 1)
    sync_api.expect(listening.player(page)).to_contain_text("Science 3")
    listening.expect_order(page, "Science 3", "Science 1")


def test_marks_made_offline_are_sent_later(page: sync_api.Page, context: sync_api.BrowserContext) -> None:
    page.goto("/")
    listening.expect_order(page, "Tech 1")
    context.set_offline(True)
    listening.choose(page, "Tech 2", "Mark as played")
    listening.expect_order(page, "Tech 1", "Tech 3")
    context.set_offline(False)
    listening.wait_for_stack(page, lambda stack: "Tech 2" not in stack)


def test_back_online_while_an_attempt_is_failing(page: sync_api.Page) -> None:
    page.goto("/")
    attempts: list[sync_api.Route] = []

    def fail(route: sync_api.Route) -> None:
        attempts.append(route)
        if len(attempts) == 1:
            route.abort()

    page.route("**/api/episodes/*/state", fail, times=2)
    listening.choose(page, "Tech 1", "Mark as played")
    deadline = time.monotonic() + 10
    while len(attempts) < 2:
        assert time.monotonic() < deadline
        page.wait_for_timeout(20)
    page.evaluate("dispatchEvent(new Event('online'))")
    attempts[1].abort()
    listening.wait_for_stack(page, lambda stack: "Tech 1" not in stack)


def test_start_and_end_are_skipped(page: sync_api.Page, server: conftest.Server) -> None:
    show = listening.saved_stack(page)["Tech 1"]["subscription_id"]
    response = page.request.patch(
        f"/api/subscriptions/{show}",
        data={"trim_start_s": 5, "trim_end_s": 20, "speed": 2},
        headers={"Origin": server.url},
    )
    assert response.ok, response.text()
    page.goto("/")
    listening.play(page, "Tech 1")
    assert listening.audio(page, "currentTime") >= 5
    assert listening.audio(page, "playbackRate") == 2
    listening.seek(page, fakeapp.EPISODE_S - 22)
    sync_api.expect(listening.player(page)).to_contain_text("Tech 2")
    listening.wait_for_position(page, 5)
    assert listening.audio(page, "currentTime") < fakeapp.EPISODE_S - 20
