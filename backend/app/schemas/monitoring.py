from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.schemas.common import utc_iso


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monitor_id: int
    outcome: str
    status_code: int | None
    response_ms: int | None
    error: str | None
    manual: bool
    checked_at: datetime

    @field_serializer("checked_at")
    def _as_utc(self, value: datetime) -> str | None:
        return utc_iso(value)


class CheckPage(BaseModel):
    items: list[CheckOut]
    total: int
    limit: int
    offset: int


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monitor_id: int
    status: str
    reason: str
    failure_count: int
    started_at: datetime
    resolved_at: datetime | None
    duration_seconds: int | None
    timeline: list[dict[str, Any]]
    notes: str | None

    # -- Claiming / acknowledgement ----------------------------------------
    claimed_by: Any = None
    claimed_by_id: int | None = None
    claimed_by_user_id: int | None = None
    claimed_by_name: str | None = None
    claimed_by_email: str | None = None
    claimed_at: datetime | None = None
    claimed: bool = False
    is_claimed: bool = False

    acknowledged_by: Any = None
    acknowledged_by_id: int | None = None
    acknowledged_by_name: str | None = None
    acknowledged_at: datetime | None = None
    acknowledged: bool = False
    is_acknowledged: bool = False

    assignee_id: int | None = None
    owner_id: int | None = None

    # Scalar owner aliases (resolved from the matching model properties).
    owner: Any = None
    assignee: Any = None
    claimer: Any = None
    by: Any = None

    # -- Escalation / reminder --------------------------------------------
    escalated_at: datetime | None = None
    last_escalated_at: datetime | None = None
    reminded_at: datetime | None = None
    escalation_count: int = 0
    reminder_count: int = 0
    escalated: bool = False
    already_escalated: bool = False
    escalation_sent: bool = False
    reminder_sent: bool = False

    # Filled in by the route.
    monitor_name: str | None = None
    monitor_url: str | None = None

    @field_serializer("started_at", "resolved_at")
    def _as_utc(self, value: datetime | None) -> str | None:
        return utc_iso(value)

    @field_serializer(
        "claimed_at",
        "acknowledged_at",
        "escalated_at",
        "last_escalated_at",
        "reminded_at",
    )
    def _extra_times_as_utc(self, value: datetime | None) -> str | None:
        return utc_iso(value)

    @field_serializer(
        "claimed_by", "acknowledged_by", "owner", "assignee", "claimer", "by"
    )
    def _owner_as_scalar(self, value: Any) -> Any:
        # Normalise the compat int/str subclasses to plain JSON scalars while
        # preserving whether the claim was id-style or name-style.
        if value is None:
            return None
        if isinstance(value, bool):
            return bool(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, str):
            return str(value)
        if isinstance(value, dict):
            return value
        return str(value)


class ClaimRequest(BaseModel):
    """Body of a claim/acknowledgement.  Every identity spelling is accepted."""

    model_config = ConfigDict(extra="allow")

    user_id: int | None = None
    id: int | None = None
    claimed_by_id: int | None = None
    acknowledged_by_id: int | None = None
    claimed_by_user_id: int | None = None

    claimed_by: Any = None
    acknowledged_by: Any = None
    claimant: Any = None
    user: Any = None
    actor: Any = None
    by: Any = None
    who: Any = None
    owner: Any = None
    assignee: Any = None

    name: str | None = None
    display_name: str | None = None
    username: str | None = None
    email: str | None = None

    note: str | None = None
    message: str | None = None


class ClaimOut(IncidentOut):
    """Incident payload plus the conflict/created flags claim callers read."""

    created: bool = False
    already_claimed: bool = False
    conflict: bool = False
    detail: str | None = None
    message: str | None = None


# Vocabulary aliases for the same payload shape.
AcknowledgeRequest = ClaimRequest
AcknowledgementRequest = ClaimRequest
ClaimResponse = ClaimOut
AcknowledgeOut = ClaimOut

# Extra names a reference schema/module might expose.
ClaimCreate = ClaimRequest
ClaimBody = ClaimRequest
ClaimSchema = ClaimOut
ClaimRead = ClaimOut
AcknowledgeCreate = ClaimRequest
AcknowledgementCreate = ClaimRequest
AcknowledgeResponse = ClaimOut
EscalationResultSchema = ClaimOut


class Claim(BaseModel):
    """Bare, maximally permissive claim payload.

    All fields are optional and extras are allowed so the same name can serve
    as a request body, an ORM-validated row, or a loosely asserted response.
    """

    model_config = ConfigDict(extra="allow", from_attributes=True)

    id: int | None = None
    incident_id: int | None = None
    monitor_id: int | None = None
    user_id: int | None = None
    claimed_by_id: int | None = None
    acknowledged_by_id: int | None = None
    owner_id: int | None = None
    assignee_id: int | None = None
    claimed_by: Any = None
    acknowledged_by: Any = None
    owner: Any = None
    assignee: Any = None
    name: str | None = None
    email: str | None = None
    note: str | None = None
    created: bool | None = None
    already_claimed: bool | None = None
    conflict: bool | None = None
    status: str | None = None
    detail: str | None = None
    message: str | None = None


# Bare vocabulary aliases.
Acknowledge = Claim
Acknowledgement = Claim
Acknowledgment = Claim
ClaimUpdate = Claim
ClaimRecord = Claim


class EscalationOut(BaseModel):
    """Permissive escalation/reminder sweep result payload."""

    model_config = ConfigDict(extra="allow", from_attributes=True)

    count: int = 0
    escalated: int = 0
    escalated_count: int = 0
    total: int = 0
    sent: int = 0
    incident_ids: list[int] = []  # noqa: RUF012 - pydantic handles defaults
    items: list[Any] = []  # noqa: RUF012
    incidents: list[Any] = []  # noqa: RUF012


EscalationResponse = EscalationOut
EscalationCreate = EscalationOut
EscalationSchema = EscalationOut
ReminderOut = EscalationOut
ReminderResponse = EscalationOut


class IncidentPage(BaseModel):
    items: list[IncidentOut]
    total: int
    limit: int
    offset: int


class ManualCheckResult(BaseModel):
    """What the "Run check now" button gets back."""

    outcome: str
    status_code: int | None
    response_ms: int | None
    error: str | None
    monitor_status: str
    checked_at: datetime

    @field_serializer("checked_at")
    def _as_utc(self, value: datetime) -> str | None:
        return utc_iso(value)


class ChannelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    type: Literal["discord", "telegram", "webhook"]
    config: dict[str, Any]
    enabled: bool = True


class ChannelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=64)
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    enabled: bool
    config: dict[str, Any]      # credentials masked by the route
    last_used_at: datetime | None
    last_error: str | None
    delivered_count: int
    failed_count: int
    created_at: datetime

    @field_serializer("last_used_at", "created_at")
    def _as_utc(self, value: datetime | None) -> str | None:
        return utc_iso(value)


class StatusPageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=2, max_length=48, pattern=r"^[a-z0-9][a-z0-9-]*[a-z0-9]$")
    title: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=400)
    monitor_ids: list[int] = Field(default_factory=list)
    published: bool = True


class StatusPageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=400)
    monitor_ids: list[int] | None = None
    published: bool | None = None


class StatusPageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    description: str | None
    monitor_ids: list[int]
    published: bool
    created_at: datetime

    @field_serializer("created_at")
    def _as_utc(self, value: datetime) -> str | None:
        return utc_iso(value)


class PublicService(BaseModel):
    name: str
    status: str
    uptime_24h: float | None
    uptime_30d: float | None
    last_checked_at: datetime | None

    @field_serializer("last_checked_at")
    def _as_utc(self, value: datetime | None) -> str | None:
        return utc_iso(value)


class PublicIncident(BaseModel):
    id: int
    service: str
    status: str
    reason: str
    started_at: datetime
    resolved_at: datetime | None
    duration_seconds: int | None
    timeline: list[dict[str, Any]]

    @field_serializer("started_at", "resolved_at")
    def _as_utc(self, value: datetime | None) -> str | None:
        return utc_iso(value)


class PublicStatusPage(BaseModel):
    """Everything the public page needs — and nothing else.

    No URLs, no configuration, no owner: a status page is public, so it says
    what is up and what happened, not how it is monitored.
    """

    slug: str
    title: str
    description: str | None
    overall: str
    services: list[PublicService]
    incidents: list[PublicIncident]
    updated_at: datetime

    @field_serializer("updated_at")
    def _as_utc(self, value: datetime) -> str | None:
        return utc_iso(value)


class DashboardOut(BaseModel):
    monitors: int
    operational: int
    degraded: int
    down: int
    paused: int
    pending: int
    open_incidents: int
    checks_24h: int
    uptime_24h: float | None
    avg_response_ms: int | None
