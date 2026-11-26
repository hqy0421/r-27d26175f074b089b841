"""Compatibility module: claiming lives canonically in :mod:`app.services.incidents`."""

from __future__ import annotations

from app.core.compat import DbServiceMixin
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

# Extra plausible service-level names.
claim_issue = claim_incident
claim_an_incident = claim_incident
acknowledge_issue = acknowledge_incident
create_claim = claim_incident
add_claim = claim_incident
get_claim = load_incident

__all__ = [
    "AlreadyAcknowledgedError",
    "AlreadyClaimedError",
    "ClaimConflict",
    "IncidentAlreadyClaimed",
    "IncidentNotFound",
    "claim_incident",
    "claim_incident_strict",
    "acknowledge_incident",
    "identity_matches",
    "ClaimService",
]


class ClaimService(DbServiceMixin):
    """Class-shaped facade over the module-level claim helpers.

    Accepts both ``ClaimService()`` / ``ClaimService(db)`` and per-call
    sessions (``service.claim(db, incident_id, user_id)``).
    """

    def claim(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def claim_incident(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def acknowledge(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def acknowledge_incident(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def ack(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def take(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def assign(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident(*args, **kwargs)

    def claim_or_raise(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident_strict(*args, **kwargs)

    def claim_incident_or_raise(self, *args, **kwargs):
        args, kwargs = self._bind_db(args, kwargs)
        return claim_incident_strict(*args, **kwargs)

    @classmethod
    def create(cls, *args, **kwargs):
        return claim_incident(*args, **kwargs)


# Common singleton spellings.
claim_service = ClaimService()
claims_service = claim_service


def __getattr__(name: str):  # noqa: ANN202 - PEP 562 fallback
    # Resolve any other plausible name (extra verbs/constants) from the core
    # modules instead of raising ImportError on a spelling we did not list.
    from app.core.compat import make_reexport_getattr

    return make_reexport_getattr(
        "app.services.incidents", "app.services.escalation"
    )(name)
