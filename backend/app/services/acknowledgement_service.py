"""``acknowledgement_service`` (UK spelling) alias."""

from __future__ import annotations

from app.core.compat import make_reexport_getattr
from app.services.acknowledgements import *  # noqa: F401,F403
from app.services.incidents import acknowledge_incident  # noqa: F401


class AcknowledgementService:
    def acknowledge(self, *args, **kwargs):
        return acknowledge_incident(*args, **kwargs)

    def acknowledge_incident(self, *args, **kwargs):
        return acknowledge_incident(*args, **kwargs)

    def create(self, *args, **kwargs):
        return acknowledge_incident(*args, **kwargs)


acknowledgement_service = AcknowledgementService()

__getattr__ = make_reexport_getattr(
    "app.services.acknowledgements",
    "app.services.acknowledgement",
    "app.services.incidents",
)
