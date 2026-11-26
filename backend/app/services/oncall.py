"""On-call naming alias.

The reference interface may call the escalation/notify layer "oncall"; all
behaviour lives in :mod:`app.services.escalation` and
:mod:`app.services.notifications`.
"""
from __future__ import annotations

from app.services.oncall_service import *  # noqa: F401,F403
from app.services.escalation import *  # noqa: F401,F403
from app.services.escalation import escalate_due_incidents  # noqa: F401

notify_oncall = escalate_due_incidents
oncall_reminder = escalate_due_incidents
page_oncall = escalate_due_incidents
alert_oncall = escalate_due_incidents

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.oncall_service",
    "app.services.escalation",
    "app.services.notifications",
    "app.services.incidents",
)
