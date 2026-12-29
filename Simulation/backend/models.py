"""Pydantic models for scenario configuration validation.

The YAML experiment files remain the source of truth for batch experiments.
These models validate configurations submitted through the REST API and UI,
provide defaults for S1/S2/S3, and reject invalid values early.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parent.parent


class GatewayConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_rate_rec_s: float | None = Field(default=None, gt=0)
    queue_capacity: int | None = Field(default=None, ge=1)
    backpressure: bool = True
    max_retries: int = Field(default=2, ge=0, le=20)
    retry_delay_s: float = Field(default=0.05, ge=0)
    enabled: bool | None = None


class LedgerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Literal["fast", "normal", "slow", "congested"] = "normal"
    median_s: float | None = Field(default=None, gt=0)
    sigma: float | None = Field(default=None, ge=0, le=5)
    failure_rate: float | None = Field(default=None, ge=0, le=1)
    max_retries: int = Field(default=3, ge=0, le=20)
    retry_delay_s: float = Field(default=0.5, ge=0)
    unavailable_windows: list[Any] = Field(default_factory=list)
    time_varying: list[dict[str, Any]] = Field(default_factory=list)


class AuditConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal[
        "hybrid", "verify_after_commit", "periodic_full", "random_sampling", "on_demand"
    ] = "hybrid"
    period_s: float = Field(default=10.0, gt=0)
    sample_fraction: float = Field(default=0.1, ge=0, le=1)
    on_demand_times_s: list[float] = Field(default_factory=lambda: [300.0, 480.0])


class TamperConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal[
        "pre_anchoring", "historical", "multiple", "selective", "repeated"
    ] = "pre_anchoring"
    fields: list[Literal["payload", "timestamp", "counter", "salt", "device_id"]] = Field(
        default_factory=lambda: ["payload"]
    )
    n_records: int = Field(default=3, ge=1, le=100)
    n_events: int = Field(default=3, ge=1, le=100)


class TrafficConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_s: float = Field(default=60.0, gt=0)
    burst_duration_s: float = Field(default=10.0, ge=0)
    burst_multiplier: float = Field(default=4.0, gt=0)
    phase_s: float = 0.0


class ReputationConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    methods: list[Literal["ewma", "sliding_window"]] = Field(default_factory=lambda: ["ewma"])
    alphas: list[float] = Field(default_factory=lambda: [0.8, 0.9, 0.95])
    taus: list[float] = Field(default_factory=lambda: [0.5, 0.6, 0.7, 0.8])
    sliding_window_size: int = Field(default=20, ge=1, le=10000)
    tau_modes: list[Literal["fixed", "adaptive"]] = Field(default_factory=lambda: ["fixed"])
    adaptive_tau_k: float = Field(default=2.0, ge=0)
    adaptive_tau_min: float = Field(default=0.3, ge=0, le=1)
    adaptive_tau_max: float = Field(default=0.9, ge=0, le=1)
    severity_weights: dict[str, float] = Field(default_factory=dict)
    alpha: float | None = Field(default=None, gt=0, lt=1)
    tau: float | None = Field(default=None, gt=0, lt=1)
    method: Literal["ewma", "sliding_window"] | None = None

    @field_validator("alphas")
    @classmethod
    def _alphas_ok(cls, v: list[float]) -> list[float]:
        for x in v:
            if not (0.0 < float(x) < 1.0):
                raise ValueError("alphas must be in (0,1)")
        return v

    @field_validator("taus")
    @classmethod
    def _taus_ok(cls, v: list[float]) -> list[float]:
        for x in v:
            if not (0.0 <= float(x) <= 1.0):
                raise ValueError("taus must be in [0,1]")
        return v


class ManualConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    mean_delay_s: float = Field(default=300.0, ge=0)
    sigma: float = Field(default=0.5, ge=0)
    miss_prob: float = Field(default=0.0, ge=0, le=1)
    profiles: dict[str, dict[str, float]] = Field(default_factory=dict)


class FairnessConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alert_threshold: float = Field(default=3.0, gt=0)
    alert_window_s: float = Field(default=300.0, gt=0)


class GatewayBatchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_size: int = Field(default=50, ge=1)
    interval_s: float = Field(default=15.0, gt=0)


class AttackConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    compromise_fraction: float = Field(default=0.02, ge=0, le=1)
    compromise_count: int | None = Field(default=None, ge=0, le=10000)
    violation_prob: float = Field(default=0.25, ge=0, le=1)
    intermittent_on_s: float = Field(default=0.0, ge=0)
    intermittent_off_s: float = Field(default=0.0, ge=0)
    coordinated: bool = False
    coordination_period_s: float = Field(default=60.0, gt=0)
    coordination_window_s: float = Field(default=10.0, ge=0)


class ScenarioConfig(BaseModel):
    """Validated scenario configuration. Scenario-specific keys are allowed via extra."""

    model_config = ConfigDict(extra="allow")

    scenario: Literal["s1", "s2", "s3"]
    duration_s: float = Field(default=600.0, gt=0, le=86400)
    warmup_s: float = Field(default=0.0, ge=0)
    num_devices: int = Field(default=100, ge=1, le=5000)
    lambda_global: float = Field(default=50.0, gt=0, le=100000)
    lambda_levels: list[float] | None = None
    seeds: list[int] = Field(default_factory=lambda: list(range(30)))
    timestamp_window_s: float = Field(default=30.0, gt=0)
    batch_sizes: list[int] | None = None
    intervals_s: list[float] | None = None
    audit_period_s: float | None = None
    audit_strategies: list[str] | None = None
    tamper_scenarios: list[str] | None = None
    tamper_time_range_fraction: list[float] = Field(default_factory=lambda: [0.3, 0.7])
    include_baseline: bool = False
    traffic_pattern: Literal["constant", "bursty"] = "constant"
    traffic: TrafficConfig = Field(default_factory=TrafficConfig)
    gateway: GatewayConfig = Field(default_factory=GatewayConfig)
    ledger: LedgerConfig = Field(default_factory=LedgerConfig)
    audit: AuditConfig = Field(default_factory=AuditConfig)
    tamper: TamperConfig = Field(default_factory=TamperConfig)
    reputation: ReputationConfig = Field(default_factory=ReputationConfig)
    manual: ManualConfig = Field(default_factory=ManualConfig)
    fairness: FairnessConfig = Field(default_factory=FairnessConfig)
    gateway_batch: GatewayBatchConfig = Field(default_factory=GatewayBatchConfig)
    attack: AttackConfig = Field(default_factory=AttackConfig)
    manual_mean_delay_s: float | None = None
    periodic_s: list[float] = Field(default_factory=lambda: [60.0, 300.0])
    policies: list[str] = Field(
        default_factory=lambda: ["anchor_all", "reject_pending", "anchor_mark_revoked"]
    )
    subscenarios: dict[str, dict[str, Any]] = Field(default_factory=dict)
    output_csv: str | None = None

    # live single-strategy selectors (optional)
    strategy: Literal["manual", "periodic", "reputation"] | None = None
    method: Literal["ewma", "sliding_window", "manual", "periodic"] | None = None
    alpha: float | None = Field(default=None, gt=0, lt=1)
    tau: float | None = Field(default=None, gt=0, lt=1)
    periodic_interval_s: float | None = Field(default=None, gt=0)
    manual_profile: Literal["normal", "delayed", "missed"] | None = None
    policy: Literal["anchor_all", "reject_pending", "anchor_mark_revoked"] | None = None
    batch_size: int | None = Field(default=None, ge=1)
    interval_s: float | None = Field(default=None, gt=0)
    seed: int | None = None

    @field_validator("seeds")
    @classmethod
    def _seeds_ok(cls, v: list[int]) -> list[int]:
        if not v:
            raise ValueError("at least one seed is required")
        if len(v) > 1000:
            raise ValueError("too many seeds")
        if any(int(s) < 0 for s in v):
            raise ValueError("seeds must be non-negative integers")
        return [int(s) for s in v]

    @field_validator("tamper_time_range_fraction")
    @classmethod
    def _frac_ok(cls, v: list[float]) -> list[float]:
        if len(v) != 2 or not (0 <= v[0] <= v[1] <= 1):
            raise ValueError("tamper_time_range_fraction must be [low, high] with 0<=low<=high<=1")
        return v

    @model_validator(mode="after")
    def _check_consistency(self) -> "ScenarioConfig":
        if self.warmup_s >= self.duration_s:
            raise ValueError("warmup_s must be smaller than duration_s")
        if self.scenario == "s1":
            if self.batch_sizes is not None and any(b < 1 for b in self.batch_sizes):
                raise ValueError("batch_sizes must be >= 1")
            if self.intervals_s is not None and any(t <= 0 for t in self.intervals_s):
                raise ValueError("intervals_s must be > 0")
        if self.scenario == "s2" and not self.subscenarios:
            self.subscenarios = {
                "s2a": {"violation_prob": 0.30, "benign_violation_prob": 0.01, "compromised": True},
                "s2c": {"violation_prob": 0.0, "benign_violation_prob": 0.03, "compromised": False},
            }
        if self.policies and any(p not in ("anchor_all", "reject_pending", "anchor_mark_revoked") for p in self.policies):
            raise ValueError("unknown revocation policy in policies")
        return self

    def to_engine_dict(self) -> dict[str, Any]:
        """Full config dict including extra scenario-specific fields for the engine."""
        data = self.model_dump(exclude_none=True)
        # drop live-only selectors not used by batch modules
        for k in ("strategy", "method", "periodic_interval_s", "manual_profile", "policy", "seed"):
            data.pop(k, None)
        if self.scenario == "s1":
            data["lambda_levels"] = list(self.lambda_levels or [self.lambda_global])
            data["batch_sizes"] = list(self.batch_sizes or [10, 50])
            data["intervals_s"] = list(self.intervals_s or [1, 15])
            if data.get("audit_period_s") is not None:
                data["audit"]["period_s"] = data["audit_period_s"]
        if self.scenario == "s3":
            data["attack"] = {**self.attack.model_dump(exclude_none=True)}
            if self.policy:
                data["policies"] = [self.policy]
        if self.scenario == "s2" and self.subscenarios:
            data["subscenarios"] = self.subscenarios
        return data


DEFAULT_CONFIG_FILES = {
    "s1": "configs/s1_batch_interval.yaml",
    "s2": "configs/s2_revocation.yaml",
    "s3": "configs/s3_combined.yaml",
}


def load_default_config(scenario: str) -> dict[str, Any]:
    if scenario not in DEFAULT_CONFIG_FILES:
        raise ValueError(f"unknown scenario: {scenario!r}")
    path = ROOT / DEFAULT_CONFIG_FILES[scenario]
    raw = yaml.safe_load(path.read_text())
    # validates and returns a plain serialisable dict
    return ScenarioConfig.model_validate(raw).model_dump(exclude_none=True)
