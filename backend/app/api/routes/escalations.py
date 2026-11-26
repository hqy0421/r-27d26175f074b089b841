"""Route-layout alias: escalation endpoints live in :mod:`...incidents`."""
from __future__ import annotations

from app.api.routes.incidents import (  # noqa: F401
    escalate_one_route,
    router,
    run_escalations_route,
)
