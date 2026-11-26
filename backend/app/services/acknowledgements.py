"""Plural UK-spelling alias for the acknowledgement/claim service."""
from __future__ import annotations

from app.services.claims import *  # noqa: F401,F403
from app.services.incidents import (  # noqa: F401
    ack,
    ack_incident,
    acknowledge,
    acknowledge_incident,
    acknowledge_or_raise,
    claim,
    claim_incident,
    claim_incident_strict,
)

acknowledgements = acknowledge_incident
create_acknowledgement = acknowledge_incident
add_acknowledgement = acknowledge_incident
record_acknowledgement = acknowledge_incident

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.claims",
    "app.services.escalation",
)
