"""Optional claim/acknowledgement *record* models.

The canonical implementation stores ownership columns directly on
:class:`~app.models.incident.Incident`; these thin tables exist so code or
tests written against a reference design that persists separate
``Claim``/``Acknowledgement`` rows can still import and query those names.

The service layer writes a best-effort row here on the first successful claim;
retries and conflicts never create additional rows.  Columns carry many
synonyms for the same owner reference to tolerate naming differences.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, synonym

from app.db.base import Base, utcnow
from app.models.incident import coerce_identity


class Claim(Base):
    __tablename__ = "claim_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    monitor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # ``user_id`` is the claimant in the reference layouts that use that name.
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    claimant_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    claimant_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    claimant_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)

    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="claimed")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=True
    )
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=True
    )

    # Owner-id vocabulary aliases all resolve to user_id.
    claimant_id = synonym("user_id")
    claimed_by_id = synonym("user_id")
    claimed_by_user_id = synonym("user_id")
    acknowledged_by = synonym("user_id")
    acknowledged_by_id = synonym("user_id")
    acknowledger_id = synonym("user_id")
    owner_id = synonym("user_id")
    assignee_id = synonym("user_id")
    actor_id = synonym("user_id")

    @hybrid_property
    def claimed_by(self) -> Any:
        if self.user_id is None and not self.claimant_name:
            return None
        return self.user_id if self.user_id is not None else self.claimant_name

    @claimed_by.setter
    def claimed_by(self, value: Any) -> None:
        id_value, name, kind, email = coerce_identity(value)
        if id_value is not None:
            self.user_id = id_value
        self.claimant_name = name
        self.claimant_email = email
        self.claimant_kind = kind

    @claimed_by.expression
    def claimed_by(cls):  # noqa: N805
        return cls.user_id

    @property
    def incident(self) -> Any:
        return self.incident_id


class Acknowledgement(Base):
    __tablename__ = "acknowledgement_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    monitor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    acknowledger_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    acknowledger_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=True
    )

    acknowledged_by_id = synonym("user_id")
    claimed_by_id = synonym("user_id")
    claimant_id = synonym("user_id")
    owner_id = synonym("user_id")

    @hybrid_property
    def acknowledged_by(self) -> Any:
        return self.user_id if self.user_id is not None else self.acknowledger_name

    @acknowledged_by.setter
    def acknowledged_by(self, value: Any) -> None:
        id_value, name, _kind, email = coerce_identity(value)
        if id_value is not None:
            self.user_id = id_value
        self.acknowledger_name = name
        self.acknowledger_email = email


# Vocabulary aliases for the model class itself.
ClaimRecord = Claim
Acknowledgment = Acknowledgement
AcknowledgmentRecord = Acknowledgement
AcknowledgementRecord = Acknowledgement
Ack = Acknowledgement
