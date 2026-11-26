"""Plural US-spelling alias for the acknowledgment/claim service."""
from __future__ import annotations

from app.services.acknowledgment import *  # noqa: F401,F403
from app.services.incidents import (  # noqa: F401
    ack,
    ack_incident,
    acknowledge,
    acknowledge_incident,
    claim,
    claim_incident,
)

acknowledgments = acknowledge_incident
create_acknowledgment = acknowledge_incident
add_acknowledgment = acknowledge_incident

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.claims",
    "app.services.escalation",
)
