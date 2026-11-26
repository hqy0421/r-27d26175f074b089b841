"""Singular/plural claim-module alias for :mod:`app.services.incidents`."""

from __future__ import annotations

from app.services.claims import *  # noqa: F401,F403
from app.services.incidents import (  # noqa: F401
    AlreadyAcknowledgedError,
    AlreadyClaimedError,
    ClaimConflict,
    IncidentAlreadyClaimed,
    IncidentNotFound,
    ack,
    ack_incident,
    acknowledge,
    acknowledge_incident,
    acknowledge_or_raise,
    assign_incident,
    claim,
    claim_incident,
    claim_incident_strict,
    claim_or_raise,
    identity_matches,
    load_incident,
    take_incident,
)

acknowledgement = acknowledge_incident
create_acknowledgement = acknowledge_incident
add_acknowledgement = acknowledge_incident
create_acknowledgment = acknowledge_incident

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.claims",
    "app.services.escalation",
)
