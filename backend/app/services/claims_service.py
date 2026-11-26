"""``claims_service`` spelling alias."""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.claim_service import *  # noqa: F401,F403
from app.services.claims import ClaimService, claim_service  # noqa: F401

claims_service = claim_service

__getattr__ = make_reexport_getattr(
    "app.services.claims",
    "app.services.incidents",
    "app.services.escalation",
)
