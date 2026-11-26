"""``reminder_service`` spelling alias for the shared escalation/reminder sweep."""

from __future__ import annotations

from app.core.compat import DbServiceMixin, make_reexport_getattr
from app.services.reminder import *  # noqa: F401,F403
from app.services.reminders import *  # noqa: F401,F403
from app.services.escalation import (  # noqa: F401
    EscalationResult,
    process_reminders,
    send_reminders,
)


class ReminderService(DbServiceMixin):
    def send_due(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return process_reminders(*args, **kwargs)

    def run(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return process_reminders(*args, **kwargs)

    def process(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return process_reminders(*args, **kwargs)

    def send_reminders(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return process_reminders(*args, **kwargs)


reminder_service = ReminderService()

__getattr__ = make_reexport_getattr(
    "app.services.reminders",
    "app.services.reminder",
    "app.services.escalation",
)
