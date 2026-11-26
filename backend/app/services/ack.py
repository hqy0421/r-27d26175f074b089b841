"""``ack`` module spelling alias."""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.incidents import (  # noqa: F401
    ack,
    ack_incident,
    acknowledge,
    acknowledge_incident,
    claim_incident,
)

__getattr__ = make_reexport_getattr(
    "app.services.incidents",
    "app.services.acknowledgements",
)
