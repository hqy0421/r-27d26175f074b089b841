"""Route-layout alias: claim endpoints are registered in :mod:`...incidents`."""
from __future__ import annotations

from app.api.routes.incidents import (  # noqa: F401
    claim_collection_route,
    claim_incident_route,
    router,
)
