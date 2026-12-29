"""Database models. See docs/DESIGN.md §7 for the full schema and the reasoning.

Rules: every relationship is ``lazy="raise"`` (async SQLAlchemy can't lazy-load; this makes a
forgotten eager load fail loudly). Ids are UUIDv7 strings (time-sortable).
"""

import datetime as dt
import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from podpod.db import UTCDateTime, utcnow


def new_id() -> str:
    return str(uuid.uuid7())


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {dt.datetime: UTCDateTime(), str: String(), bool: Boolean()}  # ruff: ignore[mutable-class-default]


class User(Base):
    __tablename__ = "user"

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    display_name: Mapped[str | None]
    email: Mapped[str | None]  # last seen from the provider; display only
    is_admin: Mapped[bool] = mapped_column(default=False)
    disabled_at: Mapped[dt.datetime | None]
    invited_by_id: Mapped[str | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[dt.datetime | None]

    identities: Mapped[list[Identity]] = relationship(
        back_populates="user",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    invited_by: Mapped[User | None] = relationship(remote_side="User.id", lazy="raise")


class Identity(Base):
    """An OIDC account linked to a user. (issuer, subject) is the identity; email is not."""

    __tablename__ = "identity"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    issuer: Mapped[str]
    subject: Mapped[str]
    email: Mapped[str | None]
    email_verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    last_login_at: Mapped[dt.datetime | None]

    user: Mapped[User] = relationship(back_populates="identities", lazy="raise")


class AuthSession(Base):
    """A signed-in browser. Only a hash of the cookie value is stored."""

    __tablename__ = "session"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[dt.datetime]
    user_agent: Mapped[str | None] = mapped_column(Text)

    user: Mapped[User] = relationship(lazy="raise")


class Invite(Base):
    """A single-use sign-up link. Only a hash of the token is stored: the link is shown once."""

    __tablename__ = "invite"

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(unique=True)
    grants_admin: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[dt.datetime]
    used_at: Mapped[dt.datetime | None]
    used_by_id: Mapped[str | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    revoked_at: Mapped[dt.datetime | None]

    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id], lazy="raise")
    used_by: Mapped[User | None] = relationship(foreign_keys=[used_by_id], lazy="raise")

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

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    url: Mapped[str] = mapped_column(unique=True)  # updated on permanent redirect
    etag: Mapped[str | None]
    last_modified: Mapped[str | None]
    fetched_at: Mapped[dt.datetime | None]  # last attempt, successful or not
    last_success_at: Mapped[dt.datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None]
    author: Mapped[str | None]
    artwork_url: Mapped[str | None]
    link: Mapped[str | None]
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class Episode(Base):
    __tablename__ = "episode"
    __table_args__ = (
        UniqueConstraint("feed_id", "guid_hash"),
        Index("ix_episode_backlog", "feed_id", "pub_date"),
    )

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    feed_id: Mapped[str] = mapped_column(ForeignKey("feed.id", ondelete="CASCADE"))
    guid_hash: Mapped[str]  # see podpod.feeds.parse.episode_identity
    guid: Mapped[str | None]
    title: Mapped[str]
    pub_date: Mapped[dt.datetime]
    duration_s: Mapped[int | None]  # from the feed; corrected from the file once known
    enclosure_url: Mapped[str]
    enclosure_type: Mapped[str | None]
    enclosure_length: Mapped[int | None]
    is_video: Mapped[bool] = mapped_column(default=False)
    itunes_episode: Mapped[int | None]
    itunes_season: Mapped[int | None]
    episode_type: Mapped[str | None]  # full | trailer | bonus
    feed_index: Mapped[int]  # position in the feed document at last fetch (0 = first)
    part_index: Mapped[int | None]  # "2" of "2/4" (§4.4, filled by group detection)
    part_total: Mapped[int | None]
    group_key: Mapped[str | None]
    link: Mapped[str | None]
    description: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    gone_from_feed_at: Mapped[dt.datetime | None]  # feeds prune old items; we keep them

    feed: Mapped[Feed] = relationship(lazy="raise")


# --- Per-user state ------------------------------------------------------------------------


class Subscription(Base):
    __tablename__ = "subscription"
    __table_args__ = (UniqueConstraint("user_id", "feed_id"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    feed_id: Mapped[str] = mapped_column(ForeignKey("feed.id"), index=True)
    rank: Mapped[str]  # fractional index (podpod.ranking)
    pivot_at: Mapped[dt.datetime | None]  # §4.3; NULL = the beginning
    oldest_at: Mapped[dt.datetime | None]  # age limit before the pivot; NULL = none
    subscribed_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    filters_json: Mapped[str] = mapped_column(Text, default="[]")
    trim_start_s: Mapped[int] = mapped_column(default=0)
    trim_end_s: Mapped[int] = mapped_column(default=0)
    speed: Mapped[float | None]
    hold_incomplete_groups: Mapped[bool] = mapped_column(default=False)
    paused: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[dt.datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    feed: Mapped[Feed] = relationship(lazy="raise")


class EpisodeState(Base):
    """What a user did with an episode. No row = never touched."""

    __tablename__ = "episode_state"
    __table_args__ = (
        CheckConstraint("status IN ('played', 'dismissed')", name="status"),
        CheckConstraint("status_source IN ('completed', 'manual')", name="status_source"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    episode_id: Mapped[str] = mapped_column(
        ForeignKey("episode.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    # position_at and status_at are when it happened on the device: the latest wins.
    position_s: Mapped[float] = mapped_column(default=0)
    position_at: Mapped[dt.datetime | None]
    listened_s: Mapped[float] = mapped_column(default=0)
    last_played_at: Mapped[dt.datetime | None]
    status: Mapped[str | None]  # NULL = open
    status_source: Mapped[str | None]
    status_at: Mapped[dt.datetime | None]
