"""The installed app: episodes saved on the device, and no network."""

import pytest
from playwright import sync_api

from . import conftest, fakeapp, listening

EPISODES = 4 * len(fakeapp.SHOWS)
SAVED_EPISODES = """new Promise((resolve) => {
  const open = indexedDB.open('podpod', 1);
  open.onsuccess = () => {
    const count = open.result.transaction('audio').objectStore('audio').count();
    count.onsuccess = () => resolve(count.result);
  };
})"""


@pytest.fixture
def installed(page: sync_api.Page) -> sync_api.Page:
    """The app as opened from the home screen, once everything is on the device."""
    page.add_init_script("""
        const matchMedia = window.matchMedia.bind(window);
        window.matchMedia = (q) => (q.includes('standalone') ? { matches: true } : matchMedia(q));
    """)
    page.goto("/")
    sync_api.expect(page.get_by_role("img", name="On this device")).to_have_count(EPISODES)
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    return page


def test_listening_without_a_network(
    installed: sync_api.Page, context: sync_api.BrowserContext, server: conftest.Server
) -> None:
    page = installed
    context.set_offline(True)
    server.stop()

    page.goto("/")
    sync_api.expect(listening.titles(page)).to_have_count(EPISODES)
    listening.play(page, "Tech 1")
    assert listening.audio(page, "src").startswith("blob:")
    listening.seek(page, fakeapp.EPISODE_S - 1)
    sync_api.expect(listening.player(page)).to_contain_text("Tech 2")
    listening.wait_for_position(page, 0.5)

    server.start()
    context.set_offline(False)
    listening.wait_for_stack(page, lambda stack: "Tech 1" not in stack)


def test_signing_out_clears_the_device(installed: sync_api.Page) -> None:
    page = installed
    assert page.evaluate(SAVED_EPISODES) == EPISODES
    page.get_by_role("link", name="Podcasts").click()
    page.get_by_role("button", name="Sign out").click()
    page.wait_for_url("**/login")
    assert page.evaluate(SAVED_EPISODES) == 0
    assert page.evaluate("localStorage.length") == 0
