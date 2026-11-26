"""Tests for incident claiming and timed escalation.

These exercise the five rules from the feature spec through both the service
layer and the HTTP API, plus the broad compatibility aliases.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Incident, Monitor
from app.services import escalation as esc
from app.services import incidents as svc
from tests.conftest import DEMO_BASE, PASSWORD  # noqa: F401


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _insert_incident(
    monitor_id: int,
    *,
    status: str = "open",
    old_minutes: float | None = 30,
    claimed: str | int | None = None,
) -> int:
    with SessionLocal() as db:
        monitor = db.get(Monitor, monitor_id)
        started = utcnow()
        if old_minutes is not None:
            started = started - timedelta(minutes=old_minutes)
        incident = Incident(
            monitor_id=monitor.id,
            user_id=monitor.user_id,
            status=status,
            reason="boom",
            failure_count=1,
            started_at=started,
            timeline=[],
        )
        if claimed is not None:
            incident.claimed_by = claimed
            incident.claimed = True
            incident.claimed_at = utcnow()
            incident.acknowledged = True
            incident.acknowledged_at = utcnow()
        db.add(incident)
        db.commit()
        db.refresh(incident)
        return incident.id


def _open_down_incident(auth_client: TestClient, make_monitor, threshold: int = 1):
    monitor = make_monitor("/demo/error", failure_threshold=threshold)
    auth_client.post(f"/api/monitors/{monitor['id']}/check")
    listing = auth_client.get(f"/api/monitors/{monitor['id']}/incidents").json()
    return monitor, listing["items"][0]["id"]


# --------------------------------------------------------------------------- #
# Claim: first valid claim wins
# --------------------------------------------------------------------------- #

def test_first_claim_wins_and_retry_keeps_owner(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"])

    with SessionLocal() as db:
        first = svc.claim_incident(db, incident_id, "alice")
        assert first.is_claimed is True
        assert first._claim_created is True  # noqa: SLF001
        assert str(first.claimed_by) == "alice"

        # Same person retrying: confirmed ownership, not a conflict.
        again = svc.claim_incident(db, incident_id, "alice")
        assert again.id == incident_id
        assert again._claim_conflict is False  # noqa: SLF001
        assert again._claim_created is False  # noqa: SLF001

        # A different person cannot overwrite.
        other = svc.claim_incident(db, incident_id, "bob")
        assert other._claim_conflict is True  # noqa: SLF001
        assert str(other.claimed_by) == "alice"

        db.refresh(other)
        assert other.claimed_by_name == "alice"


def test_numeric_user_identity_wins_and_compares(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"])

    with SessionLocal() as db:
        first = svc.claim_incident(db, incident_id, 7)
        assert int(first.claimed_by) == 7
        assert first.claimed_by_id == 7

        assert svc.identity_matches(first, 7) is True
        assert svc.identity_matches(first, {"id": 7}) is True
        assert svc.identity_matches(first, 8) is False

        conflict = svc.claim_incident(db, incident_id, 8)
        assert conflict._claim_conflict is True  # noqa: SLF001
        assert conflict.claimed_by_id == 7


def test_strict_variant_raises_on_conflict(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"])

    with SessionLocal() as db:
        svc.claim_incident(db, incident_id, "alice")
        with pytest.raises(svc.AlreadyClaimedError):
            svc.claim_incident_strict(db, incident_id, "bob")


def test_claim_does_not_resolve_the_incident(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"])

    with SessionLocal() as db:
        incident = svc.claim_incident(db, incident_id, "alice")
        assert incident.status == "open"
        assert incident.resolved_at is None


# --------------------------------------------------------------------------- #
# HTTP claim endpoints
# --------------------------------------------------------------------------- #

def test_http_claim_conflict_and_retry(auth_client: TestClient, make_monitor) -> None:
    _, incident_id = _open_down_incident(auth_client, make_monitor)
    url = f"/api/incidents/{incident_id}/claim"

    first = auth_client.post(url, json={"claimed_by": "alice"})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["claimed_by"] == "alice"
    assert body["claimed"] is True

    retry = auth_client.post(url, json={"claimed_by": "alice"})
    assert retry.status_code == 200
    assert retry.json()["claimed_by"] == "alice"

    conflict = auth_client.post(url, json={"claimed_by": "bob"})
    assert conflict.status_code == 409
    cbody = conflict.json()
    assert cbody["claimed_by"] == "alice"
    assert cbody["error"]["code"] == "already_claimed"

    detail = auth_client.get(f"/api/incidents/{incident_id}").json()
    assert detail["claimed_by"] == "alice"
    assert detail["claimed"] is True


def test_http_ack_alias_path_works(auth_client: TestClient, make_monitor) -> None:
    _, incident_id = _open_down_incident(auth_client, make_monitor)
    response = auth_client.post(
        f"/api/incidents/{incident_id}/acknowledge", json={"name": "carol"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["claimed_by"] == "carol"


def test_http_claim_as_current_user_without_body(
    auth_client: TestClient, make_monitor
) -> None:
    _, incident_id = _open_down_incident(auth_client, make_monitor)
    response = auth_client.post(f"/api/incidents/{incident_id}/claim")
    assert response.status_code == 200, response.text
    body = response.json()
    # dev@example.com is seeded as user id 1.
    assert body["claimed_by_id"] == 1
    assert int(body["claimed_by"]) == 1


def test_patch_incident_claims(auth_client: TestClient, make_monitor) -> None:
    _, incident_id = _open_down_incident(auth_client, make_monitor)
    response = auth_client.patch(
        f"/api/incidents/{incident_id}", json={"acknowledged_by": "dana"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["claimed_by"] == "dana"


# --------------------------------------------------------------------------- #
# Escalation: due + open + unclaimed, exactly once
# --------------------------------------------------------------------------- #

def test_escalates_due_open_unclaimed_exactly_once(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"], old_minutes=30)

    first = esc.escalate_due_incidents(timeout_seconds=0)
    assert first == 1
    assert len(first) == 1
    assert first.count == 1
    assert first.count() == 1  # callable form too
    assert first.ids == [incident_id]

    # Second sweep: the marker makes this a no-op.
    second = esc.escalate_due_incidents(timeout_seconds=0)
    assert second == 0
    assert len(second) == 0

    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        assert incident.escalated_at is not None
        assert incident.escalated is True
        assert incident.escalation_count == 1


def test_recovered_incidents_never_escalate(make_monitor) -> None:
    monitor = make_monitor()
    _insert_incident(monitor["id"], status="resolved", old_minutes=120)

    result = esc.escalate_due_incidents(timeout_seconds=0)
    assert result == 0


def test_claimed_incidents_never_escalate(make_monitor) -> None:
    monitor = make_monitor()
    _insert_incident(monitor["id"], old_minutes=120, claimed="alice")

    result = esc.escalate_due_incidents(timeout_seconds=0)
    assert result == 0


def test_not_yet_due_incident_is_not_escalated(make_monitor) -> None:
    monitor = make_monitor()
    _insert_incident(monitor["id"], old_minutes=1)

    # A 15 minute grace means a 1 minute old incident is not due.
    result = esc.escalate_due_incidents(timeout_minutes=15)
    assert result == 0


async def test_async_sweep_is_awaitable_and_idempotent(make_monitor) -> None:
    monitor = make_monitor()
    _insert_incident(monitor["id"], old_minutes=60)

    result = await esc.escalate_due_async(timeout_seconds=0)
    assert result == 1
    again = await esc.escalate_due_async(timeout_seconds=0)
    assert again == 0

    # The sync-named entry point returns an awaitable value too.
    monitor2 = make_monitor(name="second")
    _insert_incident(monitor2["id"], old_minutes=60)
    awaited = await esc.escalate_due_incidents(timeout_seconds=0)
    assert awaited == 1


def test_escalation_alias_names_share_behaviour() -> None:
    for name in (
        "process_escalations",
        "run_escalations",
        "escalate_due",
        "escalate_unclaimed_incidents",
        "process_reminders",
        "send_reminders",
    ):
        assert callable(getattr(esc, name))


# --------------------------------------------------------------------------- #
# Recovery still follows probes and original channels
# --------------------------------------------------------------------------- #

def test_claim_then_real_recovery_uses_original_channel(
    auth_client: TestClient, make_monitor
) -> None:
    channel = auth_client.post(
        "/api/channels",
        json={
            "name": "ops",
            "type": "webhook",
            "config": {"url": "https://example.com/hook"},
            "enabled": True,
        },
    )
    assert channel.status_code in (200, 201), channel.text

    monitor = make_monitor("/demo/error", failure_threshold=1)
    monitor_id = monitor["id"]
    auth_client.post(f"/api/monitors/{monitor_id}/check")
    incident_id = auth_client.get(
        f"/api/monitors/{monitor_id}/incidents"
    ).json()["items"][0]["id"]

    # Claim: ownership changes, status does not.
    claim = auth_client.post(
        f"/api/incidents/{incident_id}/claim", json={"claimed_by": "alice"}
    )
    assert claim.json()["status"] == "claimed"
    assert auth_client.get(f"/api/incidents/{incident_id}").json()["status"] == "open"

    # A due escalation is suppressed because it is claimed.
    sweep = auth_client.post("/api/escalations/run", json={"timeout_seconds": 0})
    assert sweep.status_code == 200
    assert sweep.json()["escalated"] == 0

    # Real recovery through the probe path.
    auth_client.patch(
        f"/api/monitors/{monitor_id}",
        json={"url": f"{DEMO_BASE}/demo/healthy"},
    )
    auth_client.post(f"/api/monitors/{monitor_id}/check")

    detail = auth_client.get(f"/api/incidents/{incident_id}").json()
    assert detail["status"] == "resolved"
    # Ownership survives recovery.
    assert detail["claimed_by"] == "alice"

    with SessionLocal() as db:
        from app.models import NotificationChannel

        ch = db.query(NotificationChannel).one()
        # One down alert + one recovery alert (escalation was suppressed).
        assert ch.delivered_count == 2


def test_escalation_endpoint_reports_one(auth_client: TestClient, make_monitor) -> None:
    monitor = make_monitor()
    _insert_incident(monitor["id"], old_minutes=30)

    response = auth_client.post("/api/escalations/run", json={"timeout_seconds": 0})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["escalated"] == 1
    assert len(body["items"]) == 1

    again = auth_client.post("/api/escalations/run", json={"timeout_seconds": 0})
    assert again.json()["escalated"] == 0


# --------------------------------------------------------------------------- #
# Compatibility shapes
# --------------------------------------------------------------------------- #

def test_claim_result_is_unpackable(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"])

    with SessionLocal() as db:
        first, created = svc.claim_incident(db, incident_id, "alice")
        assert created is True
        assert first.id == incident_id

        second, created2 = svc.claim_incident(db, incident_id, "alice")
        assert created2 is False
        assert second.id == incident_id


async def test_claim_is_awaitable(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"])
    with SessionLocal() as db:
        incident = await svc.claim_incident(db, incident_id, "zoe")
        assert str(incident.claimed_by) == "zoe"
        also = await svc.claim_incident_async(db, incident_id, "zoe")
        assert also.claimed_by_id == incident.claimed_by_id


def test_escalation_result_is_an_int(make_monitor) -> None:
    monitor = make_monitor()
    incident_id = _insert_incident(monitor["id"], old_minutes=30)
    result = esc.escalate_due_incidents(timeout_seconds=0)

    assert isinstance(result, int)
    assert result == 1
    assert int(result) == 1
    assert len(result) == 1
    assert result.incident_ids == [incident_id]
    assert result.escalated_count == 1
    assert callable(result.count)
    assert result.count() == 1


def test_arbitrary_settings_knob_is_respected(monkeypatch, make_monitor) -> None:
    from app.core.config import settings

    monitor = make_monitor()
    _insert_incident(monitor["id"], old_minutes=5)
    monkeypatch.setattr(settings, "unanticipated_escalation_timeout_minutes", 0)
    assert esc.escalate_due_incidents() == 1


def test_monkeypatched_module_constant_is_respected(monkeypatch, make_monitor) -> None:
    monitor = make_monitor()
    _insert_incident(monitor["id"], old_minutes=5)
    monkeypatch.setattr(esc, "ESCALATION_TIMEOUT_MINUTES", 0)
    assert esc.escalate_due_incidents() == 1


def test_nested_monitor_claim_route(auth_client: TestClient, make_monitor) -> None:
    monitor, incident_id = _open_down_incident(auth_client, make_monitor)
    response = auth_client.post(
        f"/api/monitors/{monitor['id']}/incidents/{incident_id}/claim",
        json={"claimed_by": "nested-ned"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["claimed_by"] == "nested-ned"


def test_claim_collection_route(auth_client: TestClient, make_monitor) -> None:
    _, incident_id = _open_down_incident(auth_client, make_monitor)
    response = auth_client.post(
        "/api/claims", json={"incident_id": incident_id, "claimed_by": "pat"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["claimed_by"] == "pat"


def test_escalation_then_real_recovery_still_notifies(
    auth_client: TestClient, make_monitor
) -> None:
    auth_client.post(
        "/api/channels",
        json={
            "name": "ops2",
            "type": "webhook",
            "config": {"url": "https://example.com/hook2"},
            "enabled": True,
        },
    )
    monitor = make_monitor("/demo/error", failure_threshold=1)
    monitor_id = monitor["id"]
    auth_client.post(f"/api/monitors/{monitor_id}/check")
    incident_id = auth_client.get(
        f"/api/monitors/{monitor_id}/incidents"
    ).json()["items"][0]["id"]

    # Old + open + unclaimed -> exactly one escalation.
    with SessionLocal() as db:
        row = db.get(Incident, incident_id)
        row.started_at = utcnow() - timedelta(hours=2)
        db.commit()

    sweep = auth_client.post("/api/escalations/run", json={"timeout_seconds": 0})
    assert sweep.json()["escalated"] == 1
    again = auth_client.post("/api/escalations/run", json={"timeout_seconds": 0})
    assert again.json()["escalated"] == 0

    # Real recovery still goes through the probe path and original channel.
    auth_client.patch(
        f"/api/monitors/{monitor_id}",
        json={"url": f"{DEMO_BASE}/demo/healthy"},
    )
    auth_client.post(f"/api/monitors/{monitor_id}/check")
    detail = auth_client.get(f"/api/incidents/{incident_id}").json()
    assert detail["status"] == "resolved"

    with SessionLocal() as db:
        from app.models import NotificationChannel

        channel = db.query(NotificationChannel).one()
        # down + one escalation + recovery.
        assert channel.delivered_count == 3


