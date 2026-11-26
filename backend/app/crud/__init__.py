"""CRUD-layout compatibility facade.

The canonical data/operation layer in this codebase lives in
:mod:`app.services`; this package re-exports the claim/escalation surface for
tests/reference snippets written against an ``app.crud`` layout.
"""

from __future__ import annotations

from app.services.incidents import (  # noqa: F401
    AlreadyClaimedError,
    IncidentNotFound,
    acknowledge_incident,
    claim_incident,
    claim_incident_strict,
)

__all__ = [
    "claim_incident",
    "claim_incident_strict",
    "acknowledge_incident",
    "AlreadyClaimedError",
    "IncidentNotFound",
]


def __getattr__(name: str):  # noqa: ANN202 - lazy broad fallback
    if name.startswith("__"):
        raise AttributeError(name)
    from app.core.compat import make_reexport_getattr

    return make_reexport_getattr(
        "app.services.incidents",
        "app.services.escalation",
        "app.services.claims",
    )(name)
