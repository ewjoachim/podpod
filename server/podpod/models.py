"""Database models.

Rules: every relationship is ``lazy="raise"`` (async SQLAlchemy can't lazy-load; this makes a
forgotten eager load fail loudly). Ids are UUIDv7 strings (time-sortable).
"""

import datetime as dt
import uuid

import sqlalchemy as sa
from sqlalchemy import orm

from podpod import db


def new_id() -> str:
    return str(uuid.uuid7())


class Base(orm.DeclarativeBase):
    metadata = sa.MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {dt.datetime: db.UTCDateTime(), str: sa.String(), bool: sa.Boolean()}  # ruff: ignore[mutable-class-default]


class User(Base):
    __tablename__ = "user"

    id: orm.Mapped[str] = orm.mapped_column(primary_key=True, default=new_id)
    display_name: orm.Mapped[str | None]
    email: orm.Mapped[str | None]  # last seen from the provider; display only
    is_admin: orm.Mapped[bool] = orm.mapped_column(default=False)
    disabled_at: orm.Mapped[dt.datetime | None]
    invited_by_id: orm.Mapped[str | None] = orm.mapped_column(sa.ForeignKey("user.id", ondelete="SET NULL"))
    created_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    last_seen_at: orm.Mapped[dt.datetime | None]

    identities: orm.Mapped[list[Identity]] = orm.relationship(
        back_populates="user",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    invited_by: orm.Mapped[User | None] = orm.relationship(remote_side="User.id", lazy="raise")


class Identity(Base):
    """An OIDC account linked to a user. (issuer, subject) is the identity; email is not."""

    __tablename__ = "identity"
    __table_args__ = (sa.UniqueConstraint("issuer", "subject"),)

    id: orm.Mapped[str] = orm.mapped_column(primary_key=True, default=new_id)
    user_id: orm.Mapped[str] = orm.mapped_column(sa.ForeignKey("user.id", ondelete="CASCADE"), index=True)
    issuer: orm.Mapped[str]
    subject: orm.Mapped[str]
    email: orm.Mapped[str | None]
    email_verified: orm.Mapped[bool] = orm.mapped_column(default=False)
    created_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    last_login_at: orm.Mapped[dt.datetime | None]

    user: orm.Mapped[User] = orm.relationship(back_populates="identities", lazy="raise")


class AuthSession(Base):
    """A signed-in browser. Only a hash of the cookie value is stored."""

    __tablename__ = "session"

    token_hash: orm.Mapped[str] = orm.mapped_column(primary_key=True)
    user_id: orm.Mapped[str] = orm.mapped_column(sa.ForeignKey("user.id", ondelete="CASCADE"), index=True)
    created_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    last_used_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    expires_at: orm.Mapped[dt.datetime]
    user_agent: orm.Mapped[str | None] = orm.mapped_column(sa.Text)

    user: orm.Mapped[User] = orm.relationship(lazy="raise")


class Invite(Base):
    """A single-use sign-up link. Only a hash of the token is stored: the link is shown once."""

    __tablename__ = "invite"

    id: orm.Mapped[str] = orm.mapped_column(primary_key=True, default=new_id)
    token_hash: orm.Mapped[str] = orm.mapped_column(unique=True)
    grants_admin: orm.Mapped[bool] = orm.mapped_column(default=False)
    note: orm.Mapped[str | None] = orm.mapped_column(sa.Text)
    created_by_id: orm.Mapped[str | None] = orm.mapped_column(sa.ForeignKey("user.id", ondelete="SET NULL"))
    created_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    expires_at: orm.Mapped[dt.datetime]
    used_at: orm.Mapped[dt.datetime | None]
    used_by_id: orm.Mapped[str | None] = orm.mapped_column(sa.ForeignKey("user.id", ondelete="SET NULL"))
    revoked_at: orm.Mapped[dt.datetime | None]

    created_by: orm.Mapped[User | None] = orm.relationship(foreign_keys=[created_by_id], lazy="raise")
    used_by: orm.Mapped[User | None] = orm.relationship(foreign_keys=[used_by_id], lazy="raise")

    def status(self, now: dt.datetime) -> str:
        if self.used_at is not None:
            return "used"
        if self.revoked_at is not None:
            return "revoked"
        if self.expires_at <= now:
            return "expired"
        return "pending"


# --- Shared catalog: fetched once, however many users subscribe -------------------------


class Feed(Base):
    __tablename__ = "feed"

    id: orm.Mapped[str] = orm.mapped_column(primary_key=True, default=new_id)
    url: orm.Mapped[str] = orm.mapped_column(unique=True)  # updated on permanent redirect
    etag: orm.Mapped[str | None]
    last_modified: orm.Mapped[str | None]
    fetched_at: orm.Mapped[dt.datetime | None]  # last attempt, successful or not
    last_success_at: orm.Mapped[dt.datetime | None]
    last_error: orm.Mapped[str | None] = orm.mapped_column(sa.Text)
    title: orm.Mapped[str | None]
    author: orm.Mapped[str | None]
    artwork_url: orm.Mapped[str | None]
    link: orm.Mapped[str | None]
    description: orm.Mapped[str | None] = orm.mapped_column(sa.Text)
    categories: orm.Mapped[list[str] | None] = orm.mapped_column(sa.JSON)
    created_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)


class Category(Base):
    """One of Apple's podcast categories."""

    __tablename__ = "category"

    name: orm.Mapped[str] = orm.mapped_column(primary_key=True)
    french: orm.Mapped[str | None]


class Episode(Base):
    __tablename__ = "episode"
    __table_args__ = (
        sa.UniqueConstraint("feed_id", "guid_hash"),
        sa.Index("ix_episode_backlog", "feed_id", "pub_date"),
    )

    id: orm.Mapped[str] = orm.mapped_column(primary_key=True, default=new_id)
    feed_id: orm.Mapped[str] = orm.mapped_column(sa.ForeignKey("feed.id", ondelete="CASCADE"))
    guid_hash: orm.Mapped[str]  # see podpod.feeds.parse.episode_identity
    guid: orm.Mapped[str | None]
    title: orm.Mapped[str]
    pub_date: orm.Mapped[dt.datetime]
    duration_s: orm.Mapped[int | None]  # from the feed; corrected from the file once known
    enclosure_url: orm.Mapped[str]
    enclosure_type: orm.Mapped[str | None]
    enclosure_length: orm.Mapped[int | None]
    is_video: orm.Mapped[bool] = orm.mapped_column(default=False)
    itunes_episode: orm.Mapped[int | None]
    itunes_season: orm.Mapped[int | None]
    episode_type: orm.Mapped[str | None]  # full | trailer | bonus
    feed_index: orm.Mapped[int]  # position in the feed document at last fetch (0 = first)
    part_index: orm.Mapped[int | None]  # "2" of "2/4", filled by feeds.groups
    part_total: orm.Mapped[int | None]
    group_key: orm.Mapped[str | None]
    link: orm.Mapped[str | None]
    image_url: orm.Mapped[str | None]
    description: orm.Mapped[str | None] = orm.mapped_column(sa.Text)
    first_seen_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    gone_from_feed_at: orm.Mapped[dt.datetime | None]  # feeds prune old items; we keep them

    feed: orm.Mapped[Feed] = orm.relationship(lazy="raise")


# --- Per-user state ------------------------------------------------------------------------


class Subscription(Base):
    __tablename__ = "subscription"
    __table_args__ = (sa.UniqueConstraint("user_id", "feed_id"),)

    id: orm.Mapped[str] = orm.mapped_column(primary_key=True, default=new_id)
    user_id: orm.Mapped[str] = orm.mapped_column(sa.ForeignKey("user.id", ondelete="CASCADE"), index=True)
    feed_id: orm.Mapped[str] = orm.mapped_column(sa.ForeignKey("feed.id"), index=True)
    rank: orm.Mapped[str]  # fractional index (podpod.ranking)
    pivot_at: orm.Mapped[dt.datetime | None]  # NULL = the beginning
    subscribed_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow)
    filters_json: orm.Mapped[str] = orm.mapped_column(sa.Text, default="{}")  # podpod.filtering.Filters
    trim_start_s: orm.Mapped[int] = orm.mapped_column(default=0)
    trim_end_s: orm.Mapped[int] = orm.mapped_column(default=0)
    speed: orm.Mapped[float | None]
    hold_incomplete_groups: orm.Mapped[bool] = orm.mapped_column(default=False)
    paused: orm.Mapped[bool] = orm.mapped_column(default=False)
    updated_at: orm.Mapped[dt.datetime] = orm.mapped_column(default=db.utcnow, onupdate=db.utcnow)

    feed: orm.Mapped[Feed] = orm.relationship(lazy="raise")


class EpisodeState(Base):
    """What a user did with an episode. No row = never touched."""

    __tablename__ = "episode_state"
    __table_args__ = (
        sa.CheckConstraint("status IN ('played')", name="status"),
        sa.CheckConstraint("status_source IN ('completed', 'manual')", name="status_source"),
    )

    user_id: orm.Mapped[str] = orm.mapped_column(
        sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True
    )
    episode_id: orm.Mapped[str] = orm.mapped_column(
        sa.ForeignKey("episode.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    # position_at and status_at are when it happened on the device: the latest wins.
    position_s: orm.Mapped[float] = orm.mapped_column(default=0)
    position_at: orm.Mapped[dt.datetime | None]
    listened_s: orm.Mapped[float] = orm.mapped_column(default=0)
    last_played_at: orm.Mapped[dt.datetime | None]
    status: orm.Mapped[str | None]  # NULL = open
    status_source: orm.Mapped[str | None]
    status_at: orm.Mapped[dt.datetime | None]
    # The series the user put it in. Empty: in none. NULL: whatever feeds.groups found.
    own_series: orm.Mapped[str | None] = orm.mapped_column(sa.String(32))
    play_next_at: orm.Mapped[dt.datetime | None]  # when it was asked for; NULL = it wasn't
