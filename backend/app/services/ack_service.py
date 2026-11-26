"""``ack_service`` spelling alias for acknowledgement/claim operations."""

from __future__ import annotations

from app.core.compat import DbServiceMixin, make_reexport_getattr
from app.services.incidents import (  # noqa: F401
    AlreadyAcknowledgedError,
    ack_incident,
    acknowledge,
    acknowledge_incident,
    claim_incident,
)


class AckService(DbServiceMixin):
    """Facade accepting both ``AckService(db)`` and per-call sessions."""

    def ack(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def acknowledge(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def acknowledge_incident(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def claim(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def claim_incident(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)


ack_service = AckService()

__getattr__ = make_reexport_getattr(
    "app.services.acknowledgements",
    "app.services.acknowledgment",
    "app.services.incidents",
)
