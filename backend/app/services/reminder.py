"""Singular reminder-module alias; reminders share the escalation sweep."""
from __future__ import annotations

from app.services.escalation import *  # noqa: F401,F403
from app.services.escalation import (  # noqa: F401
    process_reminders as send_due_reminder,
    process_reminders,
    send_reminders,
)

send_reminder = send_reminders
run_reminder = process_reminders

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.escalation",
    "app.services.incidents",
    "app.services.notifications",
)
