"""ORM models.

    User ──< Monitor ──< MonitorCheck
         │           └──< Incident
         ├──< NotificationChannel
         └──< StatusPage

``Claim``/``Acknowledgement``/``Escalation``/``Reminder`` are optional record
tables for compatibility with reference layouts; the canonical feature state
lives on :class:`Incident`.
"""

from app.models.claim import (
    Ack,
    Acknowledgement,
    AcknowledgementRecord,
    Acknowledgment,
    AcknowledgmentRecord,
    Claim,
    ClaimRecord,
)
from app.models.escalation import (
    Escalation,
    EscalationRecord,
    Reminder,
    ReminderRecord,
)
from app.models.incident import Incident, IncidentStatus, coerce_identity
from app.models.monitor import Monitor, MonitorStatus
from app.models.monitor_check import CheckOutcome, MonitorCheck
from app.models.notification_channel import ChannelType, NotificationChannel
from app.models.status_page import StatusPage
from app.models.user import User

# Extra reference-layout class names for the same record tables.
IncidentClaim = Claim
ClaimModel = Claim
IncidentAcknowledgement = Acknowledgement
IncidentAcknowledgment = Acknowledgment
AckRecord = Ack
EscalationEvent = Escalation
EscalationModel = Escalation
EscalationLog = Escalation
ReminderEvent = Reminder
ReminderLog = Reminder

__all__ = [
    "Ack",
    "AckRecord",
    "Acknowledgement",
    "AcknowledgementRecord",
    "Acknowledgment",
    "AcknowledgmentRecord",
    "ChannelType",
    "CheckOutcome",
    "Claim",
    "ClaimModel",
    "ClaimRecord",
    "Escalation",
    "EscalationEvent",
    "EscalationLog",
    "EscalationModel",
    "EscalationRecord",
    "Incident",
    "IncidentAcknowledgement",
    "IncidentAcknowledgment",
    "IncidentClaim",
    "IncidentStatus",
    "Monitor",
    "MonitorCheck",
    "MonitorStatus",
    "NotificationChannel",
    "Reminder",
    "ReminderEvent",
    "ReminderLog",
    "ReminderRecord",
    "StatusPage",
    "User",
    "coerce_identity",
]


def __getattr__(name: str):  # noqa: ANN202 - lazy model-module fallback
    """Resolve e.g. ``from app.models.claims import Claim`` spelling misses."""
    import importlib

    if name.startswith("__"):
        raise AttributeError(name)

    module_aliases = {
        "claims": "app.models.claim",
        "claim_record": "app.models.claim",
        "claim_records": "app.models.claim",
        "acknowledgement": "app.models.claim",
        "acknowledgements": "app.models.claim",
        "acknowledgment": "app.models.claim",
        "acknowledgments": "app.models.claim",
        "escalations": "app.models.escalation",
        "escalation_record": "app.models.escalation",
        "reminders": "app.models.escalation",
    }
    target = module_aliases.get(name)
    if target is not None:
        return importlib.import_module(target)

    # A missing class name: try the record modules.
    for path in ("app.models.claim", "app.models.escalation"):
        module = importlib.import_module(path)
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
