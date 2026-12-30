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
