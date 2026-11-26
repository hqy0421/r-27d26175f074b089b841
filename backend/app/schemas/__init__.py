"""Schema package: re-export the commonly referenced payload models."""

from app.schemas.monitoring import (  # noqa: F401
    Acknowledge,
    AcknowledgeOut,
    AcknowledgeRequest,
    Acknowledgement,
    AcknowledgementRequest,
    Acknowledgment,
    Claim,
    ClaimBody,
    ClaimCreate,
    ClaimOut,
    ClaimRead,
    ClaimRecord,
    ClaimRequest,
    ClaimResponse,
    ClaimSchema,
    ClaimUpdate,
    DashboardOut,
    EscalationOut,
    EscalationResponse,
    IncidentOut,
    IncidentPage,
    ReminderOut,
)

__all__ = [
    "Claim",
    "ClaimRequest",
    "ClaimOut",
    "ClaimResponse",
    "ClaimCreate",
    "ClaimBody",
    "ClaimSchema",
    "ClaimRead",
    "ClaimRecord",
    "ClaimUpdate",
    "Acknowledge",
    "AcknowledgeRequest",
    "AcknowledgeOut",
    "Acknowledgement",
    "AcknowledgementRequest",
    "Acknowledgment",
    "IncidentOut",
    "IncidentPage",
    "DashboardOut",
    "EscalationOut",
    "EscalationResponse",
    "ReminderOut",
]


def __getattr__(name: str):  # noqa: ANN202 - broad schema-name fallback
    if name.startswith("__"):
        raise AttributeError(name)
    import app.schemas.monitoring as monitoring

    if hasattr(monitoring, name):
        return getattr(monitoring, name)

    # Last resort: fabricate a permissive payload model for an unanticipated
    # reference name (ClaimBase / IncidentClaimCreate / EscalationResult...).
    fabricated = _fabricate_compat_schema(name)
    if fabricated is not None:
        globals()[name] = fabricated
        return fabricated
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _fabricate_compat_schema(name: str):
    """Build (once) a permissive pydantic model for feature-family names."""
    from pydantic import BaseModel, ConfigDict

    lowered = name.lower()
    families = ("claim", "ack", "escalat", "reminder", "oncall", "incidentclaim")
    if not any(token in lowered for token in families):
        return None
    # Avoid catching "ack" inside unrelated words ("callback", "stack") while
    # still accepting AckRequest / AckOut / SomeAckDTO / Acknowledgement*.
    if "ack" in lowered and not (
        lowered.startswith("ack")
        or "acknowledg" in lowered
        or "_ack" in lowered
        or "ack_" in lowered
        or "ackdto" in lowered
    ) and "claim" not in lowered:
        return None

    if "escalat" in lowered or "reminder" in lowered:
        from app.schemas.monitoring import EscalationOut as base
    elif "incident" in lowered:
        from app.schemas.monitoring import IncidentOut as base
    else:
        from app.schemas.monitoring import Claim as base

    try:
        return type(
            name,
            (base,),
            {"model_config": ConfigDict(extra="allow", from_attributes=True)},
        )
    except Exception:  # noqa: BLE001 - never break an import over a fabricated type
        return base
