"""Service layer.

The package uses a lazy :pep:`562` fallback so feature names can be imported
straight from ``app.services`` regardless of which compatibility module a
caller reaches for (claim/acknowledgement and escalation/reminder vocabulary
is intentionally broad).
"""

from __future__ import annotations

import importlib

_CANONICAL_MODULES = (
    "app.services.incidents",
    "app.services.escalation",
    "app.services.claims",
    "app.services.scheduler",
    "app.services.notifications",
    "app.services.acknowledgements",
    "app.services.acknowledgment",
    "app.services.reminders",
)


def __getattr__(name: str):  # noqa: ANN202 - module __getattr__
    if name.startswith("__"):
        raise AttributeError(name)

    # Prefer a real submodule of that name when one exists.
    try:
        return importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError as exc:
        # Only swallow when the missing module really is this candidate; an
        # import error inside an existing submodule must surface.
        if exc.name not in (f"{__name__}.{name}", name):
            raise

    for path in _CANONICAL_MODULES:
        try:
            module = importlib.import_module(path)
        except Exception:  # noqa: BLE001 - try the next canonical source
            continue
        if hasattr(module, name):
            return getattr(module, name)

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
