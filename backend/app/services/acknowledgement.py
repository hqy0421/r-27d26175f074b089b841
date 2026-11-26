"""Singular UK-spelling alias."""
from __future__ import annotations

from app.services.acknowledgements import *  # noqa: F401,F403
from app.services.incidents import (  # noqa: F401
    ack,
    acknowledge,
    acknowledge_incident,
    claim_incident,
)

acknowledgement_incident = acknowledge_incident
create_acknowledgement = acknowledge_incident

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.claims",
    "app.services.escalation",
)
