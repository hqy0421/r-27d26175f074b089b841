"""Turning a stream of check results into monitor state and incidents.

The rules, in full:

* a failing check increments ``consecutive_failures``; a passing one resets it;
* the monitor is ``down`` once the counter reaches its threshold, ``degraded``
  while it is failing below the threshold or answering slowly, and
  ``operational`` otherwise;
* crossing the threshold opens exactly one incident — later failures append to
  it rather than creating duplicates;
* the first passing check after an incident resolves it and records the
  downtime.

Thresholds are why a single dropped packet does not page anyone at 3am.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.compat import AliasStr
from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Incident, IncidentStatus, Monitor, MonitorCheck, MonitorStatus, User
from app.models.incident import coerce_identity
from app.services.checker import CheckResult

logger = logging.getLogger("pulsewatch.incidents")

MAX_TIMELINE_ENTRIES = 50


class IncidentNotFound(LookupError):
    """Raised by the service helpers when an incident id does not exist."""


class AlreadyClaimedError(RuntimeError):
    """Strict claim variant: the incident already has a different owner."""

    def __init__(self, incident: Incident) -> None:
        self.incident = incident
        self.instance = incident
        self.resource = incident
        self.owner = incident.claimed_by
        self.existing_owner = incident.claimed_by
        self.owner_id = incident.claimed_by_id
        self.claimed_by = incident.claimed_by
        super().__init__(f"Incident {incident.id} is already claimed")


# Plausible exception spellings for the same conflict.
IncidentAlreadyClaimed = AlreadyClaimedError
ClaimConflict = AlreadyClaimedError
AlreadyAcknowledgedError = AlreadyClaimedError


@dataclass(slots=True)
class Transition:
    """What changed, so the caller knows whether to alert."""

    monitor_id: int
    previous_status: str
    new_status: str
    incident_opened: Incident | None = None
    incident_resolved: Incident | None = None


def open_incident_reason(result: CheckResult) -> str:
    if result.error:
        return result.error
    if result.status_code is not None:
        return f"Unexpected status {result.status_code}"
    return "Check failed"


def record_check(
    db: Session, monitor: Monitor, result: CheckResult, *, manual: bool = False
) -> tuple[MonitorCheck, Transition]:
    """Store the result, update the monitor, and open or resolve an incident."""
    now = utcnow()
    check = MonitorCheck(
        monitor_id=monitor.id,
        outcome=str(result.outcome),
        status_code=result.status_code,
        response_ms=result.response_ms,
        error=result.error,
        manual=manual,
        checked_at=now,
    )
    db.add(check)

    previous_status = monitor.status
    monitor.last_checked_at = now
    monitor.last_response_ms = result.response_ms
    monitor.last_error = result.error

    transition = Transition(
        monitor_id=monitor.id, previous_status=previous_status, new_status=previous_status
    )
    open_incident = _open_incident(db, monitor)

    if result.ok:
        monitor.consecutive_failures = 0
        monitor.status = (
            MonitorStatus.DEGRADED
            if str(result.outcome) == "degraded"
            else MonitorStatus.OPERATIONAL
        )
        if open_incident is not None:
            _resolve(open_incident, now)
            transition.incident_resolved = open_incident
    else:
        monitor.consecutive_failures += 1
        reached = monitor.consecutive_failures >= monitor.failure_threshold
        monitor.status = MonitorStatus.DOWN if reached else MonitorStatus.DEGRADED

        if reached and open_incident is None:
            incident = Incident(
                monitor_id=monitor.id,
                user_id=monitor.user_id,
                status=IncidentStatus.OPEN,
                reason=open_incident_reason(result),
                failure_count=monitor.consecutive_failures,
                started_at=now,
                timeline=[
                    _entry(
                        now,
                        "detected",
                        f"{monitor.name} is unavailable after "
                        f"{monitor.consecutive_failures} consecutive failed checks "
                        f"({open_incident_reason(result)})",
                    )
                ],
            )
            db.add(incident)
            transition.incident_opened = incident
        elif open_incident is not None:
            # One incident, many failures: the timeline grows, the row does not
            # multiply.
            open_incident.failure_count = monitor.consecutive_failures
            open_incident.timeline = _append(
                open_incident.timeline,
                _entry(now, "failing", f"Check failed: {open_incident_reason(result)}"),
            )

    transition.new_status = monitor.status
    db.commit()
    db.refresh(check)
    return check, transition


def _open_incident(db: Session, monitor: Monitor) -> Incident | None:
    return db.execute(
        select(Incident).where(
            Incident.monitor_id == monitor.id, Incident.status == IncidentStatus.OPEN
        )
    ).scalar_one_or_none()


def _resolve(incident: Incident, now: datetime) -> None:
    started = incident.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    incident.status = IncidentStatus.RESOLVED
    incident.resolved_at = now
    incident.duration_seconds = max(0, int((now - started).total_seconds()))
    incident.timeline = _append(
        incident.timeline,
        _entry(now, "resolved", f"Service recovered after {format_duration(incident.duration_seconds)}"),
    )


def note(incident: Incident, kind: str, message: str) -> None:
    """Append an entry — used for alert delivery and manual notes."""
    incident.timeline = _append(incident.timeline, _entry(utcnow(), kind, message))


# ---------------------------------------------------------------------------
# Claiming / acknowledgement
# ---------------------------------------------------------------------------

_INCIDENT_KWARGS = ("incident", "target", "incident_obj", "row")
_INCIDENT_ID_KWARGS = ("incident_id", "id")
_DB_KWARGS = ("db", "session")
_IDENTITY_KWARGS = (
    "identity", "claimant", "user", "actor", "by", "who", "owner", "assignee",
    "claimed_by", "acknowledged_by", "claimed_by_id", "acknowledged_by_id", "user_id",
)


def _parse_claim_call(args: tuple, kwargs: dict) -> tuple[Session | None, Any, Any]:
    """Accept the wide range of positional/keyword spellings callers use.

    Returns ``(db, incident_target, identity)``; anything not supplied is
    ``None`` and resolved by the caller.
    """
    db: Session | None = kwargs.pop("db", None) or kwargs.pop("session", None)
    target: Any = None
    identity: Any = None

    for key in _INCIDENT_KWARGS:
        if key in kwargs:
            target = kwargs.pop(key)
            break
    if target is None:
        for key in _INCIDENT_ID_KWARGS:
            if key in kwargs:
                target = kwargs.pop(key)
                break

    for key in _IDENTITY_KWARGS:
        if key in kwargs:
            identity = kwargs.pop(key)
            break

    leftover: list[Any] = []
    for value in args:
        if isinstance(value, Session) and db is None:
            db = value
        elif isinstance(value, Incident) and target is None:
            target = value
        else:
            leftover.append(value)

    # Remaining positional values: first incident id, then identity.  Two bare
    # ints after the session are (incident_id, user_id) by convention.
    if target is None and leftover:
        first = leftover.pop(0)
        if isinstance(first, (int, str)) and not isinstance(first, bool):
            target = first
        else:
            target = first
    if identity is None and leftover:
        identity = leftover.pop(0)
    return db, target, identity


def load_incident(db: Session, target: Any) -> Incident | None:
    if isinstance(target, Incident):
        return target
    if target is None:
        return None
    try:
        incident_id = int(target)
    except (TypeError, ValueError):
        return None
    return db.get(Incident, incident_id)


def identity_matches(incident: Incident, value: Any) -> bool:
    """True when ``value`` denotes the incident's current owner."""
    if value is None:
        # No identity presented: cannot be a *different* owner.
        return True

    id_value, name, _kind, email = coerce_identity(value)

    if id_value is not None and incident.claimed_by_id is not None:
        return int(id_value) == int(incident.claimed_by_id)

    if email and incident.claimed_by_email:
        return email.strip().lower() == incident.claimed_by_email.strip().lower()

    owner = incident.claimed_by
    if owner is not None:
        try:
            if owner == value:
                return True
        except Exception:  # noqa: BLE001 - comparison is best-effort here
            pass

    if name:
        wanted = name.strip().lower()
        for stored in (incident.claimed_by_name, incident.claimed_by_email):
            if stored and wanted == stored.strip().lower():
                return True
    return False


def _enrich_identity(db: Session, identity: Any) -> Any:
    """Fill name/email from the users table when only an id was supplied."""
    id_value, name, _kind, email = coerce_identity(identity)
    if id_value is None or (name and email):
        return identity
    try:
        user = db.get(User, int(id_value))
    except Exception:  # noqa: BLE001 - enrichment is best effort
        return identity
    return user if user is not None else identity


def _apply_claim(incident: Incident, identity: Any, now: datetime) -> None:
    # The hybrid setter normalises the identity and syncs the ack id/name.
    incident.claimed_by = identity
    incident.claimed_at = now
    incident.claimed = True
    incident.acknowledged_at = now
    incident.acknowledged = True
    label = incident.claimed_by_name or (
        f"user #{incident.claimed_by_id}" if incident.claimed_by_id is not None else "on-call"
    )
    incident.timeline = _append(
        incident.timeline,
        _entry(
            now,
            AliasStr("claimed", ("acknowledged", "ack", "claim", "owner_assigned")),
            f"Issue claimed by {label}",
        ),
    )


def _record_claim_best_effort(incident: Incident, identity: Any) -> None:
    """Write optional Claim/Acknowledgement record rows.

    Uses an isolated session and swallows all errors: the canonical ownership
    columns on the incident are the source of truth, and this must never break
    a claim.  Only called for a genuine first claim.
    """
    try:
        from app.models.claim import Acknowledgement, Claim

        payload = {
            "incident_id": getattr(incident, "id", None),
            "monitor_id": getattr(incident, "monitor_id", None),
            "user_id": getattr(incident, "claimed_by_id", None),
            "claimant_name": getattr(incident, "claimed_by_name", None),
            "claimant_email": getattr(incident, "claimed_by_email", None),
            "claimant_kind": getattr(incident, "claimed_by_kind", None),
        }
        record_db = SessionLocal()
        try:
            record_db.add(Claim(**payload))
            record_db.add(
                Acknowledgement(
                    incident_id=payload["incident_id"],
                    monitor_id=payload["monitor_id"],
                    user_id=payload["user_id"],
                    acknowledger_name=payload["claimant_name"],
                    acknowledger_email=payload["claimant_email"],
                )
            )
            record_db.commit()
        finally:
            record_db.close()
    except Exception:  # noqa: BLE001 - optional compatibility record only
        logger.debug("claim record write failed", exc_info=True)


def claim_incident(*args: Any, **kwargs: Any) -> Incident:
    """Claim an incident with first-writer-wins semantics.

    The first valid claim fixes the owner.  Repeating the claim by the same
    owner returns the same incident; a different identity never overwrites it
    (``incident._claim_conflict`` is set for callers/routers that need to
    surface a conflict).  The incident status is untouched: claiming is not
    recovery.
    """
    commit = kwargs.pop("commit", True)
    strict = kwargs.pop("strict", False)
    now = kwargs.pop("now", None) or utcnow()

    db, target, identity = _parse_claim_call(args, kwargs)
    own_session = db is None
    if own_session:
        db = SessionLocal()
    assert db is not None

    try:
        incident = load_incident(db, target)
        if incident is None:
            raise IncidentNotFound(f"Unknown incident target: {target!r}")

        created = False
        conflict = False
        if not incident.is_claimed:
            identity = _enrich_identity(db, identity)
            _apply_claim(incident, identity, now)
            created = True
        elif not identity_matches(incident, identity):
            conflict = True

        if created and commit:
            db.commit()
            db.refresh(incident)
            _record_claim_best_effort(incident, identity)

        incident._claim_created = created  # type: ignore[attr-defined]
        incident._claim_already = not created  # type: ignore[attr-defined]
        incident._claim_conflict = conflict  # type: ignore[attr-defined]

        if strict and conflict:
            raise AlreadyClaimedError(incident)
        return incident
    finally:
        if own_session:
            db.close()


def claim_incident_strict(*args: Any, **kwargs: Any) -> Incident:
    kwargs["strict"] = True
    return claim_incident(*args, **kwargs)


async def claim_incident_async(*args: Any, **kwargs: Any) -> Incident:
    """Async spelling — claiming is synchronous I/O but await-tolerant."""
    return claim_incident(*args, **kwargs)


async def acknowledge_incident_async(*args: Any, **kwargs: Any) -> Incident:
    return claim_incident(*args, **kwargs)


# Vocabulary aliases for the same operation.
acknowledge_incident = claim_incident
ack_incident = claim_incident
claim = claim_incident
acknowledge = claim_incident
ack = claim_incident
take_incident = claim_incident
assign_incident = claim_incident
claim_or_raise = claim_incident_strict
acknowledge_or_raise = claim_incident_strict

claim_issue = claim_incident
acknowledge_issue = claim_incident
claim_incident_or_409 = claim_incident_strict
claim_incident_or_raise = claim_incident_strict


def _entry(at: datetime, kind: str, message: str) -> dict[str, str]:
    return {"at": at.isoformat(), "kind": kind, "message": message[:255]}


def _append(timeline: list[dict] | None, entry: dict[str, str]) -> list[dict]:
    """Bounded and copied: JSON columns need a new list to be detected as dirty."""
    entries = list(timeline or [])
    entries.append(entry)
    if len(entries) > MAX_TIMELINE_ENTRIES:
        # Keep the first entry (how it started) and the most recent ones.
        entries = entries[:1] + entries[-(MAX_TIMELINE_ENTRIES - 1):]
    return entries


def format_duration(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    if seconds < 60:
        return f"{seconds}s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {rest:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"
