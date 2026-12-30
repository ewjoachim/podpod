import pathlib
import sqlite3

from alembic import command
from podpod import migrate

NOW, THEN = "2026-12-29T12:00:00.000000+00:00", "2026-01-01T00:00:00.000000+00:00"


def test_every_migration_can_be_undone(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "test.db"
    migrate.upgrade(path)
    command.downgrade(migrate.alembic_config(path), "base")
    migrate.upgrade(path)


def test_pivot_migration_keeps_subscriptions(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "test.db"
    migrate.upgrade(path, "0002")
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO user (id, is_admin, created_at) VALUES ('u', 0, ?)", [NOW])
        for sub, mode, listen_from in [
            ("now", "follow", THEN),
            ("all", "follow", None),
            ("old", "browse", None),
        ]:
            db.execute("INSERT INTO feed (id, url, created_at) VALUES (?, ?, ?)", [sub, sub, NOW])
            db.execute(
                "INSERT INTO subscription (id, user_id, feed_id, mode, rank, listen_from, subscribed_at,"
                " filters_json, trim_start_s, trim_end_s, hold_incomplete_groups, paused, updated_at)"
                " VALUES (?, 'u', ?, ?, 'V', ?, ?, '[]', 0, 0, 0, 0, ?)",
                [sub, sub, mode, listen_from, NOW, NOW],
            )

    migrate.upgrade(path, "0003")
    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT id, pivot_at, oldest_at FROM subscription")
        assert {r[0]: r[1:] for r in rows} == {"now": (THEN, None), "all": (None, None), "old": (NOW, None)}

    command.downgrade(migrate.alembic_config(path), "0002")
    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT id, mode, listen_from FROM subscription")
        assert {r[0]: r[1:] for r in rows} == {
            "now": ("follow", THEN),
            "all": ("follow", None),
            "old": ("follow", NOW),
        }


def test_episodes_hidden_by_the_age_limit_are_marked_as_played(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "test.db"
    migrate.upgrade(path, "0005")
    days = {name: f"2026-01-0{n}T00:00:00.000000+00:00" for n, name in enumerate("abcdef", start=1)}
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO user (id, is_admin, created_at) VALUES ('u', 0, ?)", [NOW])
        for show, oldest_at in [("limited", days["e"]), ("free", None)]:
            db.execute("INSERT INTO feed (id, url, created_at) VALUES (?, ?, ?)", [show, show, NOW])
            db.execute(
                "INSERT INTO subscription (id, user_id, feed_id, rank, pivot_at, oldest_at, subscribed_at,"
                " filters_json, trim_start_s, trim_end_s, hold_incomplete_groups, paused, updated_at)"
                " VALUES (?, 'u', ?, 'V', ?, ?, ?, '[]', 0, 0, 0, 0, ?)",
                [show, show, days["f"], oldest_at, NOW, NOW],
            )
            db.executemany(
                "INSERT INTO episode (id, feed_id, guid_hash, title, pub_date, enclosure_url, is_video,"
                " feed_index, first_seen_at) VALUES (?, ?, ?, '', ?, '', 0, 0, ?)",
                [(f"{show}-{name}", show, name, day, NOW) for name, day in days.items()],
            )
        db.executemany(
            "INSERT INTO episode_state (user_id, episode_id, position_s, listened_s, last_played_at, status)"
            " VALUES ('u', ?, 5, ?, ?, ?)",
            [
                ("limited-a", 5, NOW, None),
                ("limited-b", 90, NOW, None),
                ("limited-c", 0, None, "dismissed"),
            ],
        )

    migrate.upgrade(path, "0006")
    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT episode_id, position_s, status, status_source FROM episode_state")
        assert {r[0]: r[1:] for r in rows} == {
            "limited-a": (5, "played", "manual"),
            "limited-b": (5, None, None),
            "limited-c": (5, "dismissed", None),
            "limited-d": (0, "played", "manual"),
        }


def test_dismissed_episodes_become_played(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "test.db"
    migrate.upgrade(path, "0007")
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO user (id, is_admin, created_at) VALUES ('u', 0, ?)", [NOW])
        db.execute("INSERT INTO feed (id, url, created_at) VALUES ('f', 'f', ?)", [NOW])
        for name, status, source in [
            ("a", "dismissed", "manual"),
            ("b", "played", "completed"),
            ("c", None, None),
        ]:
            db.execute(
                "INSERT INTO episode (id, feed_id, guid_hash, title, pub_date, enclosure_url, is_video,"
                " feed_index, first_seen_at) VALUES (?, 'f', ?, '', ?, '', 0, 0, ?)",
                [name, name, NOW, NOW],
            )
            db.execute(
                "INSERT INTO episode_state (user_id, episode_id, position_s, listened_s, status, status_source)"
                " VALUES ('u', ?, 5, 5, ?, ?)",
                [name, status, source],
            )

    migrate.upgrade(path, "0008")
    with sqlite3.connect(path) as db:
        rows = db.execute(
            "SELECT episode_id, position_s, status, status_source FROM episode_state ORDER BY 1"
        )
        assert list(rows) == [
            ("a", 5, "played", "manual"),
            ("b", 5, "played", "completed"),
            ("c", 5, None, None),
        ]
        assert db.execute(
            "SELECT name FROM sqlite_master WHERE name = 'ix_episode_state_episode_id'"
        ).fetchone()
