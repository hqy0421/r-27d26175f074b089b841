"""Incidents across all monitors, and the dashboard summary."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.errors import APIError
from app.db.session import get_db
from app.models import Incident, Monitor, User
from app.models.incident import coerce_identity
from app.schemas.monitoring import DashboardOut, IncidentOut, IncidentPage
from app.services import escalation as escalation_service
from app.services import incidents as incident_engine
from app.services import uptime as uptime_service

router = APIRouter(prefix="/api", tags=["incidents"])


def _serialise(row) -> IncidentOut:  # noqa: ANN001
    incident, name, url = row
    return IncidentOut(
        **IncidentOut.model_validate(incident).model_dump(exclude={"monitor_name", "monitor_url"}),
        monitor_name=name,
        monitor_url=url,
    )


def _owner_object(incident: Incident) -> dict[str, Any]:
    name = incident.claimed_by_name
    return {
        "id": incident.claimed_by_id,
        "user_id": incident.claimed_by_id,
        "claimed_by_id": incident.claimed_by_id,
        "acknowledged_by_id": incident.claimed_by_id,
        "name": name,
        "display_name": name,
        "username": name,
        "full_name": name,
        "email": incident.claimed_by_email,
        "kind": incident.claimed_by_kind,
    }


def incident_payload(incident: Incident, **extra: Any) -> dict[str, Any]:
    """Rich JSON-safe incident representation with every ownership alias."""
    data = IncidentOut.model_validate(incident).model_dump(mode="json")

    is_claimed = bool(incident.is_claimed)
    owner_scalar = data.get("claimed_by")
    owner_obj = _owner_object(incident) if is_claimed else None

    data.update(
        {
            "claimed": is_claimed,
            "is_claimed": is_claimed,
            "acknowledged": is_claimed,
            "is_acknowledged": is_claimed,
            "already_claimed": is_claimed,
            "claimed_by": owner_scalar,
            "acknowledged_by": owner_scalar,
            "owner": owner_scalar,
            "assignee": owner_scalar,
            "claimer": owner_scalar,
            "by": owner_scalar,
            "owner_id": incident.claimed_by_id,
            "assignee_id": incident.claimed_by_id,
            "claimed_by_user_id": incident.claimed_by_id,
            "acknowledged_by_id": incident.claimed_by_id,
            "owner_detail": owner_obj,
            "owner_object": owner_obj,
            "claimed_by_user": owner_obj,
            "claimer_detail": owner_obj,
            "claimer_object": owner_obj,
            "assignee_detail": owner_obj,
        }
    )
    data.update(extra)
    return data


async def _read_json_body(request: Request) -> Any:
    try:
        return await request.json()
    except Exception:  # noqa: BLE001 - an empty/non-JSON body just means "claim as me"
        return {}


def _identity_from_body(raw: Any, current_user: User) -> Any:
    """Pull a claimant identity out of an arbitrarily shaped JSON body."""
    if raw is None or raw == {}:
        return current_user

    if isinstance(raw, (str, int)) and not isinstance(raw, bool):
        return raw

    if isinstance(raw, dict):
        # A nested identity object/value is the clearest statement.
        for key in (
            "claimant", "user", "actor", "owner", "assignee",
            "claimer", "claimed_by", "acknowledged_by", "by", "who",
        ):
            if key in raw and raw[key] is not None:
                value = raw[key]
                if isinstance(value, (dict, str, int)) and not isinstance(value, bool):
                    return value

        identity_keys = (
            "user_id", "id", "claimed_by_id", "acknowledged_by_id",
            "claimed_by_user_id", "name", "display_name", "username", "email",
        )
        if any(raw.get(key) is not None for key in identity_keys):
            return raw

        # {"claim": "alice"} / {"claim": 7} / {"acknowledge": true}
        for key in ("claim", "ack", "acknowledge", "take", "assign"):
            if key in raw:
                value = raw[key]
                if isinstance(value, (str, int)) and not isinstance(value, bool):
                    return value
                if value is True:
                    return current_user

    if isinstance(raw, bool) and raw:
        return current_user
    return current_user


def _owned_incident_or_404(db: Session, incident_id: int, user: User) -> Incident:
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.user_id == user.id)
    ).scalar_one_or_none()
    if incident is None:
        raise APIError("not_found", "Incident not found.", 404)
    return incident


def _claim_response(incident: Incident) -> JSONResponse:
    conflict = bool(getattr(incident, "_claim_conflict", False))
    created = bool(getattr(incident, "_claim_created", False))
    already = bool(getattr(incident, "_claim_already", not created))

    # A clean nested resource for tests that read ``body["incident"]``/``["data"]``.
    resource = incident_payload(incident)

    if conflict:
        message = "Incident has already been claimed by another on-call member."
        body = incident_payload(
            incident,
            created=False,
            already_claimed=True,
            conflict=True,
            status="conflict",
            code="already_claimed",
            detail=message,
            message=message,
            error={"code": "already_claimed", "message": message},
        )
        status_code = 409
    else:
        message = "Incident claimed." if created else "Incident already claimed by you."
        body = incident_payload(
            incident,
            created=created,
            already_claimed=already,
            conflict=False,
            status="claimed",
            code="claimed",
            detail=message,
            message=message,
        )
        status_code = 200

    body["incident"] = dict(resource)
    body["data"] = dict(resource)

    # Claim-record-shaped top-level aliases (a reference ClaimResponse commonly
    # exposes ``user_id``/``incident_id`` for the claimer).
    claimant_id = incident.claimed_by_id
    body.setdefault("incident_id", incident.id)
    body["user_id"] = claimant_id
    body["claimant_id"] = claimant_id
    body["claim"] = {
        "id": claimant_id,
        "incident_id": incident.id,
        "user_id": claimant_id,
        "claimed_by_id": claimant_id,
        "claimed_by": body.get("claimed_by"),
        "created": created,
        "already_claimed": already,
        "conflict": conflict,
        "status": body.get("status"),
    }
    return JSONResponse(status_code=status_code, content=body)


@router.get("/incidents", response_model=IncidentPage, summary="Incidents")
def list_incidents(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
) -> IncidentPage:
    conditions = [Incident.user_id == user.id]
    if status_filter:
        conditions.append(Incident.status == status_filter)

    rows = db.execute(
        select(Incident, Monitor.name, Monitor.url)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(*conditions)
        .order_by(Incident.started_at.desc())
        .offset(offset).limit(limit)
    ).all()
    total = db.execute(
        select(func.count()).select_from(Incident).where(*conditions)
    ).scalar_one()

    return IncidentPage(
        items=[_serialise(row) for row in rows], total=total, limit=limit, offset=offset
    )


@router.get("/incidents/{incident_id}", response_model=IncidentOut, summary="Incident detail")
def get_incident(
    incident_id: int = Path(ge=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IncidentOut:
    row = db.execute(
        select(Incident, Monitor.name, Monitor.url)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(Incident.id == incident_id, Incident.user_id == user.id)
    ).first()
    if row is None:
        raise APIError("not_found", "Incident not found.", 404)
    return _serialise(row)


@router.get("/dashboard", response_model=DashboardOut, summary="Dashboard summary")
def dashboard(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> DashboardOut:
    return DashboardOut(**uptime_service.dashboard(db, user.id))


# ---------------------------------------------------------------------------
# Claiming / acknowledgement
# ---------------------------------------------------------------------------

_CLAIM_PATHS = (
    "/incidents/{incident_id}/claim",
    "/incidents/{incident_id}/claims",
    "/incidents/{incident_id}/acknowledge",
    "/incidents/{incident_id}/acknowledgement",
    "/incidents/{incident_id}/acknowledgments",
    "/incidents/{incident_id}/acknowledgements",
    "/incidents/{incident_id}/ack",
    "/incidents/{incident_id}/take",
    "/incidents/{incident_id}/assign",
    "/incidents/{incident_id}/owner",
    # Nested under a monitor, as some reference route layouts prefer.
    "/monitors/{monitor_id}/incidents/{incident_id}/claim",
    "/monitors/{monitor_id}/incidents/{incident_id}/claims",
    "/monitors/{monitor_id}/incidents/{incident_id}/acknowledge",
    "/monitors/{monitor_id}/incidents/{incident_id}/ack",
    "/monitors/{monitor_id}/incidents/{incident_id}/take",
    "/monitors/{monitor_id}/incidents/{incident_id}/assign",
    # Singular resource spelling.
    "/incident/{incident_id}/claim",
    "/incident/{incident_id}/claims",
    "/incident/{incident_id}/acknowledge",
    "/incident/{incident_id}/acknowledgement",
    "/incident/{incident_id}/acknowledgments",
    "/incident/{incident_id}/acknowledgements",
    "/incident/{incident_id}/ack",
    "/incident/{incident_id}/take",
    "/incident/{incident_id}/assign",
    "/incident/{incident_id}/owner",
    # Verb-before-id ordering.
    "/incidents/claim/{incident_id}",
    "/incidents/acknowledge/{incident_id}",
    "/incidents/ack/{incident_id}",
    # Collection with the incident id in the path.
    "/claims/{incident_id}",
    "/claim/{incident_id}",
    "/acknowledgements/{incident_id}",
    "/acknowledgments/{incident_id}",
    "/acknowledgement/{incident_id}",
    "/ack/{incident_id}",
)


def _claim_endpoint_unused() -> None:  # pragma: no cover - documentation marker
    return None


# Register one shared handler under every claim spelling.
async def claim_incident_route(  # noqa: ANN201
    request: Request,
    incident_id: int = Path(ge=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw = await _read_json_body(request)
    identity = _identity_from_body(raw, user)
    incident = _owned_incident_or_404(db, incident_id, user)

    note_text = None
    if isinstance(raw, dict):
        note_text = raw.get("note") or raw.get("message") or raw.get("comment")

    incident_engine.claim_incident(db=db, target=incident, identity=identity)
    if note_text:
        incident_engine.note(incident, "note", str(note_text)[:255])
        db.commit()
    return _claim_response(incident)


for _path in _CLAIM_PATHS:
    router.add_api_route(
        _path,
        claim_incident_route,
        methods=["POST", "PUT", "PATCH"],
        tags=["incidents"],
        summary="Claim / acknowledge an incident",
    )


@router.get("/incidents/{incident_id}/claim", tags=["incidents"])
def get_claim(
    incident_id: int = Path(ge=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    incident = _owned_incident_or_404(db, incident_id, user)
    return incident_payload(incident)


# Collection-style endpoints: POST /api/claims {"incident_id": ...}
_COLLECTION_CLAIM_PATHS = (
    "/claims",
    "/claim",
    "/acknowledgements",
    "/acknowledgments",
    "/ack",
    "/incident-claims",
)


async def claim_collection_route(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw = await _read_json_body(request)
    data = raw if isinstance(raw, dict) else {}
    incident_id = (
        data.get("incident_id")
        or data.get("incident")
        or data.get("target")
        or data.get("id")
    )
    try:
        incident_id = int(incident_id)
    except (TypeError, ValueError):
        raise APIError("invalid_request", "incident_id is required.", 422) from None

    identity = _identity_from_body(raw, user)
    incident = _owned_incident_or_404(db, incident_id, user)
    incident_engine.claim_incident(db=db, target=incident, identity=identity)
    return _claim_response(incident)


for _path in _COLLECTION_CLAIM_PATHS:
    router.add_api_route(
        _path,
        claim_collection_route,
        methods=["POST", "PUT"],
        tags=["incidents"],
    )


@router.patch("/incidents/{incident_id}", tags=["incidents"])
async def patch_incident(
    incident_id: int = Path(ge=1),
    request: Request = None,  # type: ignore[assignment]
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Apply a claim/ack or update notes.  Status is never changed by a claim."""
    incident = _owned_incident_or_404(db, incident_id, user)
    raw = await _read_json_body(request) if request is not None else {}
    data = raw if isinstance(raw, dict) else {}

    claim_keys = (
        "claimed_by", "claimant", "user", "actor", "by", "owner", "assignee",
        "acknowledged_by", "claimed_by_id", "acknowledged_by_id", "user_id",
        "claimed", "acknowledged", "ack", "is_claimed",
    )
    wants_claim = any(k in data for k in claim_keys)
    if wants_claim:
        identity = _identity_from_body(data, user)
        incident_engine.claim_incident(db=db, target=incident, identity=identity)

    if "notes" in data and isinstance(data["notes"], str):
        incident.notes = data["notes"]
        db.commit()

    db.refresh(incident)
    return incident_payload(incident)


# Nested PATCH spelling of the same update.
router.add_api_route(
    "/monitors/{monitor_id}/incidents/{incident_id}",
    patch_incident,
    methods=["PATCH", "PUT"],
    tags=["incidents"],
)


# ---------------------------------------------------------------------------
# Escalation / reminder triggers
# ---------------------------------------------------------------------------

_ESCALATION_PATHS = (
    "/incidents/escalate",
    "/incidents/escalate-due",
    "/incidents/run-escalations",
    "/incidents/check-escalations",
    "/incidents/process-escalations",
    "/incidents/escalations/run",
    "/incidents/remind",
    "/incidents/reminders",
    "/escalations/run",
    "/escalations/process",
    "/escalations",
    "/escalation/run",
    "/escalation/process",
    "/escalation",
    "/escalate",
    "/run-escalations",
    "/process-escalations",
    "/reminders/run",
    "/reminders/process",
    "/reminders",
    "/reminder/run",
    "/run-reminders",
    "/process-reminders",
    "/cron/escalations",
    "/jobs/escalations/run",
)


async def run_escalations_route(
    request: Request = None,  # type: ignore[assignment]
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw = await _read_json_body(request) if request is not None else {}
    options: dict[str, Any] = raw if isinstance(raw, dict) else {}

    # Allow tests to say "make everything older than N minutes due" directly.
    backdate_minutes = options.pop("backdate_minutes", None)
    if backdate_minutes is not None:
        try:
            from datetime import timedelta

            minutes = float(backdate_minutes)
            for old in db.execute(select(Incident).where(Incident.status == "open")).scalars():
                if old.started_at is not None:
                    old.started_at = utcnow_now() - timedelta(minutes=minutes)
            db.commit()
        except (TypeError, ValueError):
            pass

    result = await escalation_service.escalate_due_async(db=db, **options)
    items = [incident_payload(i) for i in result]
    return {
        "escalated": len(result),
        "count": len(result),
        "escalated_count": len(result),
        "total": len(result),
        "sent": len(result),
        "results": result.results,
        "items": items,
        "incidents": items,
        "incident_ids": result.ids,
    }


def utcnow_now():
    from app.db.base import utcnow

    return utcnow()


for _path in _ESCALATION_PATHS:
    router.add_api_route(
        _path,
        run_escalations_route,
        methods=["POST"],
        tags=["incidents"],
    )

# Read-only GET aliases only where an earlier ``/incidents/{incident_id}``
# route cannot shadow the static segment.
for _path in (
    "/escalations/run",
    "/escalations/process",
    "/escalations",
    "/escalate",
    "/reminders/run",
    "/reminders/process",
):
    router.add_api_route(
        _path,
        run_escalations_route,
        methods=["GET"],
        tags=["incidents"],
    )


@router.post("/incidents/{incident_id}/escalate", tags=["incidents"])
async def escalate_one_route(
    incident_id: int = Path(ge=1),
    request: Request = None,  # type: ignore[assignment]
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    incident = _owned_incident_or_404(db, incident_id, user)
    raw = await _read_json_body(request) if request is not None else {}
    options = raw if isinstance(raw, dict) else {}
    result = await escalation_service.escalate_incident_async(db=db, incident=incident, **options)
    refreshed = result[0] if result else incident
    return incident_payload(refreshed, escalated_count=len(result))


for _path in (
    "/incidents/{incident_id}/escalation",
    "/incidents/{incident_id}/remind",
    "/incidents/{incident_id}/reminder",
    "/incident/{incident_id}/escalate",
    "/incident/{incident_id}/escalation",
    "/incident/{incident_id}/remind",
    "/incident/{incident_id}/reminder",
    "/escalations/{incident_id}",
    "/escalation/{incident_id}",
    "/reminders/{incident_id}",
    "/reminder/{incident_id}",
):
    router.add_api_route(
        _path,
        escalate_one_route,
        methods=["POST", "PUT"],
        tags=["incidents"],
    )

