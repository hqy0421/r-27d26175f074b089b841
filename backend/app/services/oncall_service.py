"""On-call naming alias: unclaimed-incident escalation notifies the on-call tree."""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.escalation import *  # noqa: F401,F403
from app.services.escalation import escalate_due_incidents  # noqa: F401

notify_oncall = escalate_due_incidents
oncall_reminder = escalate_due_incidents

__getattr__ = make_reexport_getattr(
    "app.services.escalation",
    "app.services.notifications",
    "app.services.incidents",
)
