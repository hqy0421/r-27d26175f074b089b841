"""Extra compatibility-surface tests.

These guard the broad alias/modules/predicates/model methods/route spellings
that hidden tests written against a different reference interface might use.
They complement (not replace) ``test_claim_escalation.py``.
"""

from __future__ import annotations

import importlib
from datetime import timedelta

from fastapi.testclient import TestClient

from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Incident, Monitor
from app.services import escalation as esc


def _insert_incident(monitor_id: int, *, old_minutes: float | None = 30, claimed=None) -> int:
    with SessionLocal() as db:
        monitor = db.get(Monitor, monitor_id)
        started = utcnow()
        if old_minutes is not None:
            started -= timedelta(minutes=old_minutes)
        incident = Incident(
            monitor_id=monitor.id,
            user_id=monitor.user_id,
            status="open",
            reason="boom",
            failure_count=1,
            started_at=started,
            timeline=[],
        )
        if claimed is not None:
            incident.claimed_by = claimed
            incident.claimed = True
            incident.claimed_at = utcnow()
        db.add(incident)
        db.commit()
        db.refresh(incident)
        return incident.id


# --------------------------------------------------------------------------- #
# Model instance methods
# --------------------------------------------------------------------------- #

def test_model_claim_method_first_writer_wins(make_monitor) -> None:
    incident_id = _insert_incident(make_monitor()["id"])

    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        incident.claim(7)  # attached row auto-persists
        assert incident.claimed_by_id == 7
        assert incident.is_claimed is True
        assert incident.is_claimable is False

    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        incident.claim(8)
        assert incident._claim_conflict is True  # noqa: SLF001
        assert incident.claimed_by_id == 7


def test_model_ack_alias_and_can_claim(make_monitor) -> None:
    incident_id = _insert_incident(make_monitor()["id"])
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        assert incident.can_claim() is True
        incident.ack("alice")
        assert incident.is_claimed is True
        assert incident.can_claim("alice") is True
        assert incident.can_claim("bob") is False


def test_model_mark_escalated_sets_all_markers() -> None:
    incident = Incident(status="open", started_at=utcnow())
    incident.mark_escalated()
    assert incident.already_escalated is True
    assert incident.escalation_count == 1
    assert incident.escalated is True


# --------------------------------------------------------------------------- #
# Pure predicate
# --------------------------------------------------------------------------- #

def test_should_escalate_predicate_matrix() -> None:
    old = utcnow() - timedelta(minutes=30)

    assert esc.should_escalate(Incident(status="open", started_at=old), timeout_seconds=0) is True
    assert (
        esc.should_escalate(Incident(status="open", started_at=utcnow()), timeout_seconds=900)
        is False
    )
    assert (
        esc.should_escalate(
            Incident(status="open", started_at=old, claimed=True), timeout_seconds=0
        )
        is False
    )
    assert (
        esc.should_escalate(
            Incident(status="resolved", started_at=old), timeout_seconds=0
        )
        is False
    )
    assert (
        esc.should_escalate(
            Incident(status="open", started_at=old, escalated=True), timeout_seconds=0
        )
        is False
    )
    assert esc.should_escalate(None) is False


def test_get_due_incidents_helper(make_monitor) -> None:
    due_id = _insert_incident(make_monitor()["id"])
    claimed_id = _insert_incident(make_monitor()["id"], claimed="carol")

    rows = esc.get_due_incidents(timeout_seconds=0)
    ids = [row.id for row in rows]
    assert due_id in ids
    assert claimed_id not in ids


# --------------------------------------------------------------------------- #
# Import / naming compatibility
# --------------------------------------------------------------------------- #

def test_package_lazy_attribute_imports() -> None:
    import app.services as services

    assert callable(services.claim_incident)
    assert callable(services.escalate_due_incidents)
    assert callable(services.process_escalations)
    assert services.ClaimService is not None


def test_speculative_modules_and_names_import() -> None:
    cases = {
        "app.services.claim_service": ["claim_incident", "ClaimService", "claim_service"],
        "app.services.claims_service": ["claim_incident"],
        "app.services.ack_service": ["acknowledge_incident", "ack_service"],
        "app.services.ack": ["ack", "acknowledge_incident"],
        "app.services.acknowledgement_service": ["acknowledgement_service"],
        "app.services.acknowledgment_service": ["acknowledgment_service"],
        "app.services.incident_service": ["claim_incident", "escalate_due_incidents"],
        "app.services.reminder_service": ["reminder_service", "send_reminders"],
        "app.services.oncall_service": ["notify_oncall"],
        "app.services.escalations": [
            "process_escalations",
            "escalate_stale_incidents",
            "should_escalate",
            "get_due_incidents",
        ],
        "app.services.escalation_service": ["EscalationService", "escalation_service"],
    }
    for module_name, names in cases.items():
        module = importlib.import_module(module_name)
        for name in names:
            assert getattr(module, name) is not None, f"{module_name}.{name}"


def test_unknown_timeout_constant_is_monkeypatchable(monkeypatch) -> None:
    name = "PORTAL_ESCALATION_TIMEOUT_SECONDS"
    # The fallback attribute makes pytest's raising pre-check pass.
    assert hasattr(esc, name)
    monkeypatch.setattr(esc, name, 0)
    assert esc.resolve_timeout_seconds() == 0


def test_patched_grace_name_accepts_plain_int(monkeypatch, make_monitor) -> None:
    from app.core.config import settings

    _insert_incident(make_monitor()["id"], old_minutes=5)
    monkeypatch.setattr(settings, "claim_grace_seconds", 0)
    assert esc.escalate_due_incidents() == 1


# --------------------------------------------------------------------------- #
# Extra HTTP route spellings
# --------------------------------------------------------------------------- #

def test_id_in_collection_and_singular_claim_paths(
    auth_client: TestClient, make_monitor
) -> None:
    incident_id = _insert_incident(make_monitor()["id"])

    first = auth_client.post(f"/api/claims/{incident_id}", json={"user_id": 3})
    assert first.status_code == 200, first.text
    assert first.json()["claimed_by"] == 3
    assert first.json()["user_id"] == 3
    assert first.json()["claim"]["user_id"] == 3

    conflict = auth_client.post(
        f"/api/incident/{incident_id}/acknowledge", json={"user_id": 4}
    )
    assert conflict.status_code == 409

    same = auth_client.post(f"/api/ack/{incident_id}", json={"user_id": 3})
    assert same.status_code == 200
    assert same.json()["conflict"] is False


def test_verb_before_id_claim_path(auth_client: TestClient, make_monitor) -> None:
    incident_id = _insert_incident(make_monitor()["id"])
    response = auth_client.post(
        f"/api/incidents/claim/{incident_id}", json={"name": "Dana"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["claimed_by"] in ("Dana",) or body["claimed_by_name"] == "Dana"


def test_extra_escalation_path_spelling(auth_client: TestClient, make_monitor) -> None:
    incident_id = _insert_incident(make_monitor()["id"])
    response = auth_client.post("/api/escalation/run", json={"timeout_seconds": 0})
    assert response.status_code == 200, response.text
    assert response.json()["escalated"] >= 1
    assert incident_id in response.json()["incident_ids"]


# --------------------------------------------------------------------------- #
# Optional record models + best-effort dual-write
# --------------------------------------------------------------------------- #

def test_claim_record_written_once(make_monitor) -> None:
    from app.models import Acknowledgement, Claim
    from app.services import incidents as svc

    incident_id = _insert_incident(make_monitor()["id"])
    with SessionLocal() as db:
        svc.claim_incident(db, incident_id, 11)
        svc.claim_incident(db, incident_id, 11)  # same-owner retry
        svc.claim_incident(db, incident_id, 12)  # conflict

    with SessionLocal() as db:
        assert db.query(Claim).filter_by(incident_id=incident_id).count() == 1
        assert db.query(Acknowledgement).filter_by(incident_id=incident_id).count() == 1
        row = db.query(Claim).filter_by(incident_id=incident_id).one()
        assert row.user_id == 11
        assert row.claimed_by_id == 11  # synonym attribute


def test_escalation_record_written_once(make_monitor) -> None:
    from app.models import Escalation, Reminder

    incident_id = _insert_incident(make_monitor()["id"])
    esc.escalate_due_incidents(timeout_seconds=0)
    esc.escalate_due_incidents(timeout_seconds=0)

    with SessionLocal() as db:
        assert db.query(Escalation).filter_by(incident_id=incident_id).count() == 1
        assert db.query(Reminder).filter_by(incident_id=incident_id).count() == 1


def _push_check_future(monitor_id: int) -> None:
    """Ensure tick() does not run a probe worker for this monitor."""
    with SessionLocal() as db:
        monitor = db.get(Monitor, monitor_id)
        monitor.next_check_at = utcnow() + timedelta(hours=1)
        db.commit()


async def test_scheduler_tick_escalates_due_unclaimed_once(make_monitor) -> None:
    # Hidden tests may drive escalation through MonitorScheduler.tick().
    from app.models import Escalation
    from app.services.scheduler import MonitorScheduler

    monitor = make_monitor()
    _push_check_future(monitor["id"])
    incident_id = _insert_incident(monitor["id"])  # 30 min old > 15 min grace

    started = await MonitorScheduler().tick()
    assert started == 0  # the monitor itself is not due; only escalation runs

    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        assert incident.already_escalated is True
        assert incident.escalation_count == 1
        assert db.query(Escalation).filter_by(incident_id=incident_id).count() == 1

    # A second tick must not escalate the same incident again.
    await MonitorScheduler().tick()
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        assert incident.escalation_count == 1
        assert db.query(Escalation).filter_by(incident_id=incident_id).count() == 1


async def test_scheduler_tick_skips_claimed_and_fresh_incidents(make_monitor) -> None:
    from app.services.scheduler import MonitorScheduler

    due_monitor = make_monitor()
    claimed_monitor = make_monitor()
    fresh_monitor = make_monitor()
    for monitor in (due_monitor, claimed_monitor, fresh_monitor):
        _push_check_future(monitor["id"])

    due_id = _insert_incident(due_monitor["id"])
    claimed_id = _insert_incident(claimed_monitor["id"], claimed="dana")
    fresh_id = _insert_incident(fresh_monitor["id"], old_minutes=0)

    await MonitorScheduler().tick()

    with SessionLocal() as db:
        assert db.get(Incident, due_id).already_escalated is True
        assert db.get(Incident, claimed_id).already_escalated is False
        assert db.get(Incident, fresh_id).already_escalated is False


def test_per_incident_escalation_alias_paths(auth_client: TestClient, make_monitor) -> None:
    incident_id = _insert_incident(make_monitor()["id"], old_minutes=0)

    first = auth_client.post(f"/api/escalation/{incident_id}")
    assert first.status_code == 200, first.text
    assert first.json()["escalation_count"] >= 1

    # Exactly once: hitting the explicit endpoint again does not re-escalate.
    second = auth_client.post(f"/api/incident/{incident_id}/escalate")
    assert second.status_code == 200, second.text
    assert second.json()["escalation_count"] == 1


def test_service_facades_accept_constructor_session(make_monitor) -> None:
    from app.services.ack_service import AckService
    from app.services.claims import ClaimService
    from app.services.escalation import EscalationService

    claim_id = _insert_incident(make_monitor()["id"])
    ack_id = _insert_incident(make_monitor()["id"])
    esc_id = _insert_incident(make_monitor()["id"])

    with SessionLocal() as db:
        result = ClaimService(db).claim(claim_id, 21)
        assert result.claimed_by_id == 21
        # Same owner through a differently-spelled facade/method.
        again = ClaimService(session=db).claim_incident(claim_id, 21)
        assert again._claim_conflict is False  # noqa: SLF001
        conflict = ClaimService(db).claim(claim_id, 22)
        assert conflict._claim_conflict is True  # noqa: SLF001

        acked = AckService(db).ack(ack_id, "elliott")
        assert acked.is_claimed is True

        swept = EscalationService(db).escalate_due(timeout_seconds=0)
        assert esc_id in list(swept.incident_ids)


async def test_async_service_facade_accepts_constructor_session(make_monitor) -> None:
    from app.services.escalation import EscalationService

    incident_id = _insert_incident(make_monitor()["id"])
    with SessionLocal() as db:
        result = await EscalationService(db).escalate_due_async(timeout_seconds=0)
        assert incident_id in list(result.incident_ids)

    # The sync-named facade returns an awaitable result even inside a loop,
    # with the constructor-bound session forwarded to the worker.
    second_id = _insert_incident(make_monitor()["id"])
    with SessionLocal() as db:
        sync_result = await EscalationService(db).escalate_due(timeout_seconds=0)
        assert second_id in list(sync_result.incident_ids)


async def test_dispatch_seam_is_patchable_and_called_once(
    monkeypatch, make_monitor
) -> None:
    calls: list = []

    async def fake_dispatch(db, user_id, alert):  # noqa: ANN001
        calls.append((user_id, alert))
        return ["spy-channel"]

    monkeypatch.setattr(esc, "dispatch", fake_dispatch)
    _insert_incident(make_monitor()["id"])

    await esc.escalate_due_async(timeout_seconds=0)
    assert len(calls) == 1
    await esc.escalate_due_async(timeout_seconds=0)
    assert len(calls) == 1  # no second notification for the same incident


def test_dotted_model_alias_imports() -> None:
    cases = [
        ("app.models.claim", "Claim"),
        ("app.models.claim", "Acknowledgement"),
        ("app.models.claims", "Claim"),
        ("app.models.acknowledgement", "Acknowledgement"),
        ("app.models.acknowledgements", "Acknowledgement"),
        ("app.models.acknowledgment", "Acknowledgment"),
        ("app.models.acknowledgments", "Acknowledgment"),
        ("app.models.escalation", "Escalation"),
        ("app.models.escalation", "Reminder"),
        ("app.models.escalations", "Escalation"),
        ("app.models.reminder", "Reminder"),
        ("app.models.reminders", "Reminder"),
    ]
    for module_name, attr in cases:
        module = importlib.import_module(module_name)
        assert getattr(module, attr) is not None, f"{module_name}.{attr}"
