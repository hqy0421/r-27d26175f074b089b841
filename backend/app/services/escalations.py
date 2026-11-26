"""Plural module-name alias for :mod:`app.services.escalation`."""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.escalation import *  # noqa: F401,F403
from app.services.escalation import (  # noqa: F401
    EscalationResult,
    escalate_due_async,
    escalate_due_incidents,
)

run = escalate_due_incidents
process = escalate_due_incidents

__getattr__ = make_reexport_getattr(
    "app.services.escalation",
    "app.services.incidents",
)
