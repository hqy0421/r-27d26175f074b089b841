"""``claim_service`` spelling alias.

The implementation lives in :mod:`app.services.incidents` with the class
facade in :mod:`app.services.claims`; the PEP 562 fallback means any other
plausible name resolves there too.
"""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.claims import *  # noqa: F401,F403
from app.services.claims import (  # noqa: F401
    ClaimService,
    claim_service,
    claims_service,
)
from app.services.incidents import claim_incident  # noqa: F401

__getattr__ = make_reexport_getattr(
    "app.services.claims",
    "app.services.incidents",
    "app.services.escalation",
)
