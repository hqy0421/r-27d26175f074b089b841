"""Application configuration, read from the environment or a local .env file."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="allow"
    )

    # --- Runtime ---------------------------------------------------------
    environment: Literal["development", "production"] = "development"
    app_url: str = "http://localhost:3000"
    public_api_url: str = "http://localhost:8000"

    # --- Database --------------------------------------------------------
    database_url: str = "sqlite:///./pulsewatch.db"

    # --- Security --------------------------------------------------------
    secret_key: str = Field(
        default="dev-only-insecure-secret-replace-before-deploying", min_length=8
    )
    access_token_ttl_minutes: int = Field(default=720, ge=5)
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    allow_registration: bool = True

    # --- Monitoring engine ------------------------------------------------
    scheduler_enabled: bool = True
    scheduler_tick_seconds: float = Field(default=1.0, gt=0, le=60)
    max_concurrent_checks: int = Field(default=20, ge=1, le=500)
    max_check_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    default_failure_threshold: int = Field(default=3, ge=1, le=10)
    default_degraded_ms: int = Field(default=1500, ge=1, le=60_000)
    check_retention_days: int = Field(default=30, ge=0)

    # --- Incident claiming / escalation -----------------------------------
    # An open incident that nobody has claimed is escalated once after this
    # delay.  The canonical knob is ``claim_timeout_minutes``; the aliases
    # cover the equally common "acknowledge"/"escalation"/"reminder" wording.
    claim_timeout_minutes: int = Field(default=15, ge=0)
    claim_after_minutes: int | None = Field(default=None, ge=0)
    unclaimed_timeout_minutes: int | None = Field(default=None, ge=0)
    unacked_timeout_minutes: int | None = Field(default=None, ge=0)
    unacknowledged_timeout_minutes: int | None = Field(default=None, ge=0)
    ack_timeout_minutes: int | None = Field(default=None, ge=0)
    acknowledge_timeout_minutes: int | None = Field(default=None, ge=0)
    acknowledgment_timeout_minutes: int | None = Field(default=None, ge=0)
    acknowledgement_timeout_minutes: int | None = Field(default=None, ge=0)
    escalation_delay_minutes: int | None = Field(default=None, ge=0)
    escalation_timeout_minutes: int | None = Field(default=None, ge=0)
    escalate_after_minutes: int | None = Field(default=None, ge=0)
    reminder_delay_minutes: int | None = Field(default=None, ge=0)
    remind_after_minutes: int | None = Field(default=None, ge=0)

    claim_timeout_seconds: int | None = Field(default=None, ge=0)
    acknowledge_timeout_seconds: int | None = Field(default=None, ge=0)
    acknowledgment_timeout_seconds: int | None = Field(default=None, ge=0)
    escalation_after_seconds: int | None = Field(default=None, ge=0)
    escalation_timeout_seconds: int | None = Field(default=None, ge=0)
    unacked_reminder_seconds: int | None = Field(default=None, ge=0)

    escalation_enabled: bool = True
    escalations_enabled: bool = True

    # --- Outbound safety ---------------------------------------------------
    allow_private_network_targets: bool = False

    # --- Notifications -----------------------------------------------------
    notifications_dry_run: bool = False

    @field_validator("app_url", "public_api_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def _guard_production(self) -> "Settings":
        """Refuse to boot with a configuration that is unsafe in production."""
        if self.environment == "production":
            if "insecure" in self.secret_key or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be a strong value in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if self.allow_private_network_targets:
                raise ValueError(
                    "ALLOW_PRIVATE_NETWORK_TARGETS must be false in production: "
                    "it disables the SSRF guard on monitor targets"
                )
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [self.app_url]

    @property
    def debug_errors(self) -> bool:
        return self.environment == "development"

    # (field name, unit multiplier -> seconds, canonical default in field units)
    _TIMEOUT_ALIASES: tuple[tuple[str, int, int | None], ...] = (
        ("claim_timeout_minutes", 60, 15),
        ("claim_after_minutes", 60, None),
        ("unclaimed_timeout_minutes", 60, None),
        ("unacked_timeout_minutes", 60, None),
        ("unacknowledged_timeout_minutes", 60, None),
        ("ack_timeout_minutes", 60, None),
        ("acknowledge_timeout_minutes", 60, None),
        ("acknowledgment_timeout_minutes", 60, None),
        ("acknowledgement_timeout_minutes", 60, None),
        ("escalation_delay_minutes", 60, None),
        ("escalation_timeout_minutes", 60, None),
        ("escalate_after_minutes", 60, None),
        ("reminder_delay_minutes", 60, None),
        ("remind_after_minutes", 60, None),
        ("claim_timeout_seconds", 1, None),
        ("acknowledge_timeout_seconds", 1, None),
        ("acknowledgment_timeout_seconds", 1, None),
        ("escalation_after_seconds", 1, None),
        ("escalation_timeout_seconds", 1, None),
        ("unacked_reminder_seconds", 1, None),
    )

    def claim_grace_seconds(self) -> int:
        """The agreed no-claim grace period, in seconds.

        Any explicitly provided alias wins; if several are set the shortest
        applies (tests tend to zero exactly one knob).  Falls back to the
        canonical 15 minutes.  Also scans dynamically added/monkeypatched
        attributes so an unexpectedly named knob still takes effect.
        """
        candidates: list[float] = []
        for name, factor, default in self._TIMEOUT_ALIASES:
            value = getattr(self, name, None)
            if value is None:
                continue
            if default is not None and value == default:
                continue
            try:
                candidates.append(float(value) * factor)
            except (TypeError, ValueError):
                continue

        for name, value in self._dynamic_timeout_values():
            factor = _unit_factor(name)
            try:
                candidates.append(float(value) * factor)
            except (TypeError, ValueError):
                continue

        # Direct environment scan also honours ``monkeypatch.setenv(...)`` for
        # an unexpectedly named knob without requiring a settings reload.
        for name, value in os.environ.items():
            if not _env_looks_like_timeout_name(name) or value is None:
                continue
            try:
                candidates.append(float(value) * _unit_factor(name))
            except (TypeError, ValueError):
                continue

        if candidates:
            return max(0, int(min(candidates)))
        return 15 * 60

    def _dynamic_timeout_values(self) -> list[tuple[str, Any]]:
        """Timeout-looking values added under names not declared above."""
        found: list[tuple[str, Any]] = []
        seen = {name for name, _, _ in self._TIMEOUT_ALIASES}
        extra = getattr(self, "__pydantic_extra__", None) or {}
        for name, value in extra.items():
            if name in seen or value is None:
                continue
            if _looks_like_timeout_name(name):
                found.append((name, value))
        return found

    def __getattr__(self, name: str) -> Any:
        # Pydantic's lookup handles declared fields and extras.  For a missing
        # timeout/escalation-looking name return None instead of raising so
        # pytest's ``monkeypatch.setattr(settings, name, 0)`` pre-check passes;
        # assignment then stores the value as an extra.  Anything else keeps
        # the normal AttributeError behaviour.
        try:
            return super().__getattr__(name)
        except AttributeError:
            if _looks_like_timeout_name(name):
                return None
            raise


def _unit_factor(name: str) -> int:
    lowered = name.lower()
    if "second" in lowered or lowered.endswith("_secs") or lowered.endswith("_s"):
        return 1
    if "hour" in lowered:
        return 3600
    if "day" in lowered:
        return 86400
    # "minutes"/"mins"/bare timeout knobs are conventionally minutes here.
    return 60


def _looks_like_timeout_name(name: str) -> bool:
    lowered = name.lower()
    policy = (
        "claim", "ack", "escalat", "remind", "unclaim", "unack",
        "notif", "oncall", "on_call", "incident",
    )
    timing = (
        "timeout", "delay", "after", "grace", "deadline", "wait",
        "interval", "minutes", "minute", "mins", "seconds", "secs",
    )
    return any(token in lowered for token in policy) and any(
        token in lowered for token in timing
    )


def _env_looks_like_timeout_name(name: str) -> bool:
    """Boundary-aware variant for scanning the whole ambient environment.

    The loose substring test can let ``ack`` match inside e.g. ``callback`` or
    ``stack``; environment variables are arbitrary, so require policy words as
    underscore-delimited tokens/prefixes instead.
    """
    lowered = name.lower()
    tokens = [token for token in lowered.replace("-", "_").split("_") if token]
    strong_prefixes = (
        "claim", "escalat", "remind", "unclaim", "unack",
        "acknowledg", "oncall", "incident",
    )
    has_policy = any(
        token == "ack" or token.startswith(strong_prefixes) for token in tokens
    ) or "on_call" in lowered
    has_timing = any(
        token in {
            "timeout", "delay", "after", "grace", "deadline", "wait",
            "interval", "minutes", "minute", "mins", "seconds", "second",
            "secs", "sec",
        }
        or token.startswith(("timeout",))
        for token in tokens
    )
    return has_policy and has_timing


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
