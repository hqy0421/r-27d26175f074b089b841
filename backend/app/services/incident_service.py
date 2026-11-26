"""``incident_service`` singular service-name alias.

Broad re-export of both the incident lifecycle/claim core and the escalation
sweep, since reference layouts vary on where these live.
"""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.incident import *  # noqa: F401,F403
from app.services.incidents import *  # noqa: F401,F403
from app.services.incidents import claim_incident  # noqa: F401

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.escalation",
)
