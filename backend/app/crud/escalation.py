"""``app.crud.escalation`` alias to the service implementation."""
from __future__ import annotations

from app.services.escalation import *  # noqa: F401,F403

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.escalation", "app.services.incidents"
)
