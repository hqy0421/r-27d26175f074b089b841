"""``app.crud.incident`` alias to the service implementation."""
from __future__ import annotations

from app.services.incident import *  # noqa: F401,F403
from app.services.incidents import *  # noqa: F401,F403

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents", "app.services.escalation", "app.services.claims"
)
