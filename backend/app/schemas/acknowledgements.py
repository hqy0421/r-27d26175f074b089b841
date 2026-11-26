"""Compatibility schema module; payload models live in :mod:`app.schemas.monitoring`."""
from __future__ import annotations

from app.schemas.acknowledgement import *  # noqa: F401,F403
from app.schemas.monitoring import *  # noqa: F401,F403

from app.core.compat import make_reexport_getattr  # noqa: E402

__getattr__ = make_reexport_getattr("app.schemas.monitoring", "app.schemas")
