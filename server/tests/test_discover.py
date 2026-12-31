import pytest
from podpod.api import search
from podpod.feeds import discover


@pytest.mark.parametrize(
    ("page", "feed"),
    [
        (
            '<link href="https://a.test/1.xml" type="application/rss+xml" rel="alternate"/>',
            "https://a.test/1.xml",
        ),
        ('<LINK REL="Alternate" TYPE="application/atom+xml" HREF="../feed">', "https://show.test/feed"),
        (
            (
                '<link rel="alternate" hreflang="fr" href="/fr">'
                '<link rel="alternate" type="application/rss+xml" href="/a?b=1&amp;c=2">'
                '<link rel="alternate" type="application/rss+xml" href="/comments">'
            ),
            "https://show.test/a?b=1&c=2",
        ),
        ('<link rel="stylesheet" href="/style.css">', None),
        ("\x00 not a page", None),
    ],
)
def test_find_feed(page: str, feed: str | None) -> None:
    assert discover.find_feed(page.encode(), "https://show.test/podcasts/one") == feed


@pytest.mark.parametrize(
    ("title", "station", "page"),
    [
        ("Le code a changé", "France Inter", "franceinter/podcasts/le-code-a-change"),
        ("LSD, la série documentaire", "France Culture", "franceculture/podcasts/lsd-la-serie-documentaire"),
        ("Au Cœur de l\u2019orchestre", "France Musique", "francemusique/podcasts/au-coeur-de-l-orchestre"),
        ("Salut l'info !", "franceinfo", "franceinfo/podcasts/salut-l-info"),
    ],
)
def test_radio_france_page(title: str, station: str, page: str) -> None:
    assert discover.radio_france_page(title, station) == f"https://www.radiofrance.fr/{page}"


def test_search_results() -> None:
    found = [
        {"collectionName": "One", "artistName": "Someone", "feedUrl": "https://one.test/feed"},
        {"collectionName": "Apple only", "artistName": "Someone"},
        {"collectionName": "Affaires sensibles", "artistName": "France Inter"},
    ]
    assert [(r.title, r.feed_url) for r in search.to_results(found)] == [
        ("One", "https://one.test/feed"),
        ("Affaires sensibles", "https://www.radiofrance.fr/franceinter/podcasts/affaires-sensibles"),
    ]
