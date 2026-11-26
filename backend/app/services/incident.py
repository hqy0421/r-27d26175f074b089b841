"""Singular module-name alias for :mod:`app.services.incidents`."""
from __future__ import annotations

from app.services.incidents import *  # noqa: F401,F403
from app.services.incidents import claim_incident  # noqa: F401

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.claims",
    "app.services.escalation",
)
