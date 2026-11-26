"""Singular module-name alias for :mod:`app.services.notifications`."""
from __future__ import annotations

from app.services.notifications import *  # noqa: F401,F403

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.notifications",
    "app.services.escalation",
)
