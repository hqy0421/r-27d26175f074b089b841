"""US-spelling alias for the acknowledgement/claim service."""
from __future__ import annotations

from app.services.acknowledgements import *  # noqa: F401,F403
from app.services.incidents import (  # noqa: F401
    AlreadyAcknowledgedError,
    AlreadyClaimedError,
    ack,
    ack_incident,
    acknowledge,
    acknowledge_incident,
    acknowledge_or_raise,
    claim,
    claim_incident,
    claim_incident_strict,
)

acknowledgment_incident = acknowledge_incident
process_acknowledgment = acknowledge_incident
create_acknowledgment = acknowledge_incident
add_acknowledgment = acknowledge_incident

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.claims",
    "app.services.escalation",
)
