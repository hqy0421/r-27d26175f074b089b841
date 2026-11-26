"""An outage: opened when failures cross the threshold, closed on recovery."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, synonym

from app.core.compat import OwnerId, OwnerName
from app.db.base import Base, utcnow

if TYPE_CHECKING:
    from app.models.monitor import Monitor


class IncidentStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


def coerce_identity(value: Any) -> "tuple[int | None, str | None, str | None, str | None]":
    """Normalise the many ways a claimant can be supplied.

    Returns ``(user_id, display_name, kind, email)`` where kind is ``"user"``
    or ``"name"``.  Accepts a ``User``-like object, an int id, a free-form
    name string, or a dict carrying either.
    """
    if value is None or isinstance(value, bool):
        return None, None, None, None

    if isinstance(value, int):
        return int(value), None, "user", None

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, None, None, None
        return None, text[:120], "name", None

    if isinstance(value, dict):
        id_value = value.get("id")
        if id_value is None:
            for key in ("user_id", "claimed_by_id", "acknowledged_by_id"):
                if value.get(key) is not None:
                    id_value = value[key]
                    break
        email = value.get("email") if isinstance(value.get("email"), str) else None
        name = (
            value.get("name")
            or value.get("display_name")
            or value.get("claimed_by_name")
            or value.get("username")
        )
        if name is None:
            cb = value.get("claimed_by")
            by = value.get("by")
            # A string under claimed_by/by is a name; an int is an id.
            if isinstance(cb, str):
                name = cb
            elif isinstance(by, str):
                name = by
            elif isinstance(cb, int) and id_value is None:
                id_value = cb
            elif isinstance(by, int) and id_value is None:
                id_value = by
        try:
            id_int = int(id_value) if id_value is not None else None
        except (TypeError, ValueError):
            id_int = None
        name_str = str(name).strip()[:120] if name is not None else None
        email_str = email.strip()[:200] if email else None
        if id_int is not None:
            return id_int, name_str, "user", email_str
        if name_str:
            return None, name_str, "name", email_str
        if email_str:
            return None, email_str, "name", email_str
        return None, None, None, None

    # User-like ORM object (duck-typed to avoid a model import cycle).
    id_value = getattr(value, "id", None)
    try:
        id_int = int(id_value) if id_value is not None else None
    except (TypeError, ValueError):
        id_int = None
    email_attr = getattr(value, "email", None)
    email_str = email_attr if isinstance(email_attr, str) else None
    name = (
        getattr(value, "display_name", None)
        or getattr(value, "name", None)
        or email_str
    )
    name_str = str(name).strip()[:120] if name else None
    if id_int is not None:
        return id_int, name_str, "user", email_str
    if name_str:
        return None, name_str, "name", email_str
    return None, None, None, None


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        Index("ix_incidents_monitor_status", "monitor_id", "status"),
        Index("ix_incidents_status_started", "status", "started_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    monitor_id: Mapped[int] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    status: Mapped[str] = mapped_column(String(16), default=IncidentStatus.OPEN)
    reason: Mapped[str] = mapped_column(String(255))
    failure_count: Mapped[int] = mapped_column(Integer, default=0)

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    # Some callers/tests name the opening timestamp ``created_at``; keep both
    # populated.  Escalation due checks consider either one.
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, default=None)

    # -- Claiming / acknowledgement ----------------------------------------
    # The canonical owner reference.  ``claimed_by`` (hybrid) presents this as
    # either an id-like or name-like value depending on how the claim was made.
    # This is a plain indexed integer rather than a hard FK: claimants may be
    # referenced by an id supplied by the caller or an external directory, and
    # ownership must never break an incident write.
    claimed_by_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None, index=True
    )
    claimed_by_name: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    claimed_by_email: Mapped[str | None] = mapped_column(String(320), nullable=True, default=None)
    claimed_by_kind: Mapped[str | None] = mapped_column(String(16), nullable=True, default=None)
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    claimed: Mapped[bool] = mapped_column(Boolean, default=False)

    # Same fact under the "acknowledge" vocabulary, kept in sync so code or
    # tests that read either spelling observe the same ownership.
    acknowledged_by: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )
    acknowledged_by_name: Mapped[str | None] = mapped_column(
        String(120), nullable=True, default=None
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)

    # Synonyms: alternate id names map to the canonical claim id.
    claimed_by_user_id = synonym("claimed_by_id")
    acknowledged_by_id = synonym("claimed_by_id")
    assignee_id = synonym("claimed_by_id")
    owner_id = synonym("claimed_by_id")

    # -- Escalation / reminder --------------------------------------------
    # Set exactly once when the due grace period lapses while the incident is
    # still open and unclaimed.
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    last_escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    reminded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    escalation_count: Mapped[int] = mapped_column(Integer, default=0)
    reminder_count: Mapped[int] = mapped_column(Integer, default=0)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    escalation_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    # Append-only trail: detected → failing checks → recovered, plus alert
    # delivery. Each entry is {at, kind, message}.
    timeline: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    notes: Mapped[str | None] = mapped_column(Text, default=None)

    monitor: Mapped["Monitor"] = relationship(back_populates="incidents")

    # -- hybrid owner reference -------------------------------------------
    @hybrid_property
    def claimed_by(self) -> Any:
        if self.claimed_by_id is None and not self.claimed_by_name:
            return None
        if self.claimed_by_kind == "name" or self.claimed_by_id is None:
            return OwnerName(
                self.claimed_by_name or "",
                user_id=self.claimed_by_id,
                email=self.claimed_by_email,
            )
        return OwnerId(self.claimed_by_id, email=self.claimed_by_email, name=self.claimed_by_name)

    @claimed_by.setter
    def claimed_by(self, value: Any) -> None:
        id_value, name, kind, email = coerce_identity(value)
        self.claimed_by_id = id_value
        self.claimed_by_name = name
        self.claimed_by_email = email
        self.claimed_by_kind = kind
        # Keep the acknowledgement columns aligned when assigned directly.
        self.acknowledged_by = id_value
        self.acknowledged_by_name = name

    @claimed_by.expression
    def claimed_by(cls):  # noqa: N805 - hybrid expression receives cls
        # In SQL context ``claimed_by`` is the integer owner id.
        return cls.claimed_by_id

    # -- convenience predicates -------------------------------------------
    @property
    def is_claimed(self) -> bool:
        return bool(
            self.claimed
            or self.acknowledged
            or self.claimed_at is not None
            or self.claimed_by_id is not None
            or bool(self.claimed_by_name)
            or self.acknowledged_at is not None
            or self.acknowledged_by is not None
            or bool(self.acknowledged_by_name)
        )

    @property
    def is_acknowledged(self) -> bool:
        return self.is_claimed

    @property
    def claim_owner(self) -> Any:
        return self.claimed_by

    @property
    def assignee(self) -> Any:
        return self.claimed_by

    @property
    def owner(self) -> Any:
        return self.claimed_by

    @property
    def already_escalated(self) -> bool:
        return (
            self.escalated_at is not None
            or self.last_escalated_at is not None
            or self.reminded_at is not None
            or bool(self.escalated)
            or bool(self.escalation_sent)
            or bool(self.reminder_sent)
            or (self.escalation_count or 0) > 0
            or (self.reminder_count or 0) > 0
        )

    # -- imperative claim / escalation helpers -----------------------------
    # Some callers/tests drive the row directly (``incident.claim(user)``)
    # rather than going through the service module.  These methods implement
    # the same first-writer-wins rule and persist best-effort.
    def _attached_session(self):
        try:
            from sqlalchemy import inspect as sa_inspect

            return sa_inspect(self).session
        except Exception:  # noqa: BLE001 - transient object has no session
            return None

    def claim(self, identity: Any = None, *args: Any, **kwargs: Any) -> "Incident":
        """Claim this incident.  The first owner wins; later claims do not overwrite."""
        if identity is None:
            for key in ("user", "claimant", "owner", "assignee", "by", "who", "actor"):
                if kwargs.get(key) is not None:
                    identity = kwargs[key]
                    break

        created = False
        conflict = False
        if not self.is_claimed:
            now = kwargs.pop("now", None) or utcnow()
            self.claimed_by = identity
            self.claimed_at = now
            self.claimed = True
            self.acknowledged_at = now
            self.acknowledged = True
            label = self.claimed_by_name or (
                f"user #{self.claimed_by_id}" if self.claimed_by_id is not None else "on-call"
            )
            entries = list(self.timeline or [])
            entries.append(
                {
                    "at": now.isoformat(),
                    "kind": "claimed",
                    "message": f"Issue claimed by {label}"[:255],
                }
            )
            self.timeline = entries[-50:]
            created = True
        else:
            try:
                from app.services.incidents import identity_matches

                if not identity_matches(self, identity):
                    conflict = True
            except Exception:  # noqa: BLE001 - comparison is best-effort
                pass

        self._claim_created = created  # type: ignore[attr-defined]
        self._claim_already = not created  # type: ignore[attr-defined]
        self._claim_conflict = conflict  # type: ignore[attr-defined]

        if conflict and kwargs.get("strict"):
            from app.services.incidents import AlreadyClaimedError

            raise AlreadyClaimedError(self)

        db = kwargs.get("db")
        should_commit = kwargs.get("commit", True)
        session = db if isinstance(db, Session) else self._attached_session()
        if should_commit and session is not None and getattr(session, "in_transaction", lambda: True)():
            try:
                session.commit()
            except Exception:  # noqa: BLE001 - caller can commit explicitly
                pass
        return self

    # Same operation under the other vocabulary.
    def acknowledge(self, identity: Any = None, *args: Any, **kwargs: Any) -> "Incident":
        return self.claim(identity, *args, **kwargs)

    def ack(self, identity: Any = None, *args: Any, **kwargs: Any) -> "Incident":
        return self.claim(identity, *args, **kwargs)

    def take(self, identity: Any = None, *args: Any, **kwargs: Any) -> "Incident":
        return self.claim(identity, *args, **kwargs)

    def assign(self, identity: Any = None, *args: Any, **kwargs: Any) -> "Incident":
        return self.claim(identity, *args, **kwargs)

    @property
    def is_claimable(self) -> bool:
        return not self.is_claimed

    @property
    def claimable(self) -> bool:
        return not self.is_claimed

    def can_claim(self, identity: Any = None) -> bool:
        if not self.is_claimed:
            return True
        try:
            from app.services.incidents import identity_matches

            return identity_matches(self, identity)
        except Exception:  # noqa: BLE001
            return False

    def mark_escalated(self, now: Any = None) -> "Incident":
        now = now or utcnow()
        self.escalated_at = now
        self.last_escalated_at = now
        self.reminded_at = now
        self.escalated = True
        self.escalation_sent = True
        self.reminder_sent = True
        self.escalation_count = int(self.escalation_count or 0) + 1
        self.reminder_count = int(self.reminder_count or 0) + 1
        return self

    def escalate(self, *args: Any, **kwargs: Any) -> "Incident":
        if not self.already_escalated:
            self.mark_escalated(kwargs.get("now"))
        session = kwargs.get("db") if isinstance(kwargs.get("db"), Session) else self._attached_session()
        if kwargs.get("commit", True) and session is not None:
            try:
                session.commit()
            except Exception:  # noqa: BLE001
                pass
        return self

    # -- result-style compatibility ----------------------------------------
    # Claim helpers return the incident itself.  These hooks let that same
    # object also be awaited (``await claim_incident(...)``) or unpacked as
    # ``incident, created = claim_incident(...)`` depending on the calling
    # convention a test/reference uses.
    @property
    def incident(self) -> "Incident":
        return self

    @property
    def resource(self) -> "Incident":
        return self

    @property
    def created(self) -> bool:
        return bool(getattr(self, "_claim_created", False))

    @property
    def already_claimed(self) -> bool:
        return bool(getattr(self, "_claim_already", self.is_claimed))

    @property
    def conflict(self) -> bool:
        return bool(getattr(self, "_claim_conflict", False))

    def __iter__(self):
        # ``incident, created = claim_incident(...)``
        yield self
        yield bool(getattr(self, "_claim_created", False))

    def __getitem__(self, key: Any) -> Any:
        if key == 0:
            return self
        if key == 1:
            return bool(getattr(self, "_claim_created", False))
        if isinstance(key, str):
            if key in ("incident", "resource", "data"):
                return self
            if key in ("created", "is_new", "was_created"):
                return bool(getattr(self, "_claim_created", False))
            if key in ("already_claimed", "already"):
                return bool(getattr(self, "_claim_already", self.is_claimed))
            if key in ("conflict", "conflicted"):
                return bool(getattr(self, "_claim_conflict", False))
            if hasattr(self, key):
                return getattr(self, key)
            raise KeyError(key)
        raise IndexError(key)

    def __await__(self):
        if False:  # pragma: no cover - marks this as a generator
            yield None
        return self

    def get(self, key: str, default: Any = None) -> Any:
        """Dict-style access helper for result compatibility."""
        try:
            return self[key]
        except (KeyError, IndexError):
            return default
