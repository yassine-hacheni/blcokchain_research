"""Simulated ledger: device registry, revocations, anchor log.

Fabric endorsement+ordering+commit latency is *modelled*, not measured on a
real Fabric network (README section 2 / threats).  The model supports
configurable latency profiles (fast/normal/slow/congested), time-varying
commit latency, temporary unavailability windows, failed transactions and
retries.  An anchor's ``committed_at`` timestamp is set when it is submitted;
queries filter on it, so batching never blocks on ledger latency.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

import numpy as np

from src.core.device import derive_seed_int

# profile -> (median_s, sigma, failure_rate)
LEDGER_PROFILES: dict[str, tuple[float, float, float]] = {
    "fast": (0.2, 0.30, 0.0),
    "normal": (0.8, 0.50, 0.0),
    "slow": (3.0, 0.80, 0.02),
    "congested": (6.0, 1.00, 0.15),
}


def sample_lognormal_median(rng: np.random.Generator, median_s: float, sigma: float) -> float:
    return float(math.exp(rng.normal(math.log(max(median_s, 1e-9)), sigma)))


def sample_lognormal_mean(rng: np.random.Generator, mean_s: float, sigma: float) -> float:
    mu = math.log(max(mean_s, 1e-9)) - sigma**2 / 2.0
    return float(math.exp(rng.normal(mu, sigma)))


@dataclass
class LedgerConditions:
    """Configurable simulated ledger behaviour (YAML ``ledger:`` section)."""

    profile: str = "normal"
    median_s: float | None = None
    sigma: float | None = None
    failure_rate: float | None = None
    max_retries: int = 3
    retry_delay_s: float = 0.5
    unavailable_windows: list[tuple[float, float]] = field(default_factory=list)
    time_varying: list[dict] = field(default_factory=list)

    @classmethod
    def from_config(cls, cfg: dict | None) -> "LedgerConditions | None":
        if not cfg:
            return None
        profile = str(cfg.get("profile", "normal"))
        if profile not in LEDGER_PROFILES:
            raise ValueError(f"unknown ledger profile: {profile!r}")
        base_med, base_sig, base_fail = LEDGER_PROFILES[profile]
        windows = []
        for w in cfg.get("unavailable_windows", []) or []:
            if isinstance(w, dict):
                windows.append((float(w["start_s"]), float(w["end_s"])))
            else:
                windows.append((float(w[0]), float(w[1])))
        tv = []
        for seg in cfg.get("time_varying", []) or []:
            tv.append({
                "start_s": float(seg.get("start_s", 0.0)),
                "end_s": float(seg.get("end_s", math.inf)),
                "median_multiplier": float(seg.get("median_multiplier", 1.0)),
                "sigma": seg.get("sigma"),
                "failure_rate": seg.get("failure_rate"),
            })
        return cls(
            profile=profile,
            median_s=float(cfg["median_s"]) if cfg.get("median_s") is not None else base_med,
            sigma=float(cfg["sigma"]) if cfg.get("sigma") is not None else base_sig,
            failure_rate=(
                float(cfg["failure_rate"]) if cfg.get("failure_rate") is not None else base_fail
            ),
            max_retries=int(cfg.get("max_retries", 3)),
            retry_delay_s=float(cfg.get("retry_delay_s", 0.5)),
            unavailable_windows=sorted(windows),
            time_varying=tv,
        )

    def params_at(self, t: float) -> tuple[float, float, float]:
        med = float(self.median_s if self.median_s is not None else LEDGER_PROFILES[self.profile][0])
        sig = float(self.sigma if self.sigma is not None else LEDGER_PROFILES[self.profile][1])
        fail = float(
            self.failure_rate
            if self.failure_rate is not None
            else LEDGER_PROFILES[self.profile][2]
        )
        for seg in self.time_varying:
            if seg["start_s"] <= t < seg["end_s"]:
                med *= float(seg.get("median_multiplier", 1.0))
                if seg.get("sigma") is not None:
                    sig = float(seg["sigma"])
                if seg.get("failure_rate") is not None:
                    fail = float(seg["failure_rate"])
        return med, sig, fail

    def unavailable_end(self, t: float) -> float | None:
        """If ``t`` falls inside an unavailability window, return its end."""
        for lo, hi in self.unavailable_windows:
            if lo <= t < hi:
                return hi
        return None


@dataclass
class CommitSchedule:
    committed_at: float | None
    attempts: int
    failed_attempts: int
    unavailable_wait_s: float
    committed: bool


@dataclass
class AnchorTx:
    """Anchor transaction <k, R, n, t, G, sigma_G> (README section 6)."""

    seq: int
    root: bytes
    n_records: int
    sealed_at: float
    committed_at: float
    gateway_id: str
    signature: bytes = b""
    leaf_keys: tuple = field(default_factory=tuple)  # simulator/auditor metadata, not signed
    committed: bool = True
    attempts: int = 1
    failed_attempts: int = 0
    unavailable_wait_s: float = 0.0
    # Post-revocation metadata: devices whose records were anchored but whose
    # source credential was revoked before commit (policy anchor_mark_revoked).
    flagged_sources: tuple = field(default_factory=tuple)
    # Device ids whose records in this anchor were rejected before commit.
    rejected_sources: tuple = field(default_factory=tuple)

    def canonical(self) -> bytes:
        gid = self.gateway_id.encode("utf-8")
        micros = int(round(self.sealed_at * 1_000_000))
        return (
            struct.pack(">qQI", self.seq, micros, self.n_records)
            + struct.pack(">I", len(gid)) + gid
            + struct.pack(">I", len(self.root)) + self.root
        )

    def ledger_bytes(self) -> int:
        extra = sum(len(s.encode("utf-8")) + 4 for s in self.flagged_sources)
        return len(self.canonical()) + len(self.signature) + extra


class SimulatedLedger:
    def __init__(self, conditions: LedgerConditions | None = None, seed: int = 0):
        self.registry: dict[str, bytes] = {}
        self.revoked_at: dict[str, float] = {}
        self.revoke_reason: dict[str, str] = {}
        self.anchors: list[AnchorTx] = []
        self.conditions = conditions
        self._rng = np.random.default_rng(derive_seed_int(seed, "ledger-commit"))
        self.stats: dict = {
            "tx_submitted": 0,
            "tx_committed": 0,
            "tx_failed": 0,
            "tx_retries": 0,
            "unavailable_wait_s": 0.0,
        }

    def register(self, device_id: str, public_key_bytes: bytes) -> None:
        self.registry[device_id] = public_key_bytes

    def public_key(self, device_id: str) -> bytes | None:
        return self.registry.get(device_id)

    def revoke(self, device_id: str, sim_time: float, reason: str) -> bool:
        if device_id in self.revoked_at:
            return False
        self.revoked_at[device_id] = float(sim_time)
        self.revoke_reason[device_id] = reason
        return True

    def is_active(self, device_id: str) -> bool:
        return device_id in self.registry and device_id not in self.revoked_at

    def schedule_commit(
        self,
        sealed_at: float,
        default_median_s: float = 0.8,
        default_sigma: float = 0.5,
    ) -> CommitSchedule:
        """Compute commit time with retries, failures, downtime and time-varying profiles."""
        cond = self.conditions
        t = float(sealed_at)
        attempts = 0
        failures = 0
        unavail_wait = 0.0
        max_retries = cond.max_retries if cond is not None else 0
        retry_delay = cond.retry_delay_s if cond is not None else 0.0
        while True:
            attempts += 1
            if cond is not None:
                end = cond.unavailable_end(t)
                if end is not None:
                    unavail_wait += end - t
                    t = end
                med, sigma, failure_rate = cond.params_at(t)
            else:
                med, sigma, failure_rate = default_median_s, default_sigma, 0.0
            latency = sample_lognormal_median(self._rng, med, sigma)
            if self._rng.random() < failure_rate:
                failures += 1
                # Failed attempt still consumes latency before the client retries.
                t = t + latency + retry_delay
                if failures > max_retries:
                    return CommitSchedule(
                        committed_at=None,
                        attempts=attempts,
                        failed_attempts=failures,
                        unavailable_wait_s=unavail_wait,
                        committed=False,
                    )
                continue
            commit = t + latency
            if cond is not None:
                end = cond.unavailable_end(commit)
                if end is not None:
                    unavail_wait += end - commit
                    t = end
                    continue
            return CommitSchedule(
                committed_at=commit,
                attempts=attempts,
                failed_attempts=failures,
                unavailable_wait_s=unavail_wait,
                committed=True,
            )

    def commit(self, anchor: AnchorTx) -> None:
        self.anchors.append(anchor)
        self.stats["tx_submitted"] += 1
        self.stats["tx_retries"] += max(0, int(anchor.attempts) - 1)
        self.stats["unavailable_wait_s"] += float(anchor.unavailable_wait_s)
        if anchor.committed:
            self.stats["tx_committed"] += 1
        else:
            self.stats["tx_failed"] += 1

    def flag_in_flight(self, device_id: str, sim_time: float) -> int:
        """Mark uncommitted anchors containing ``device_id`` as subsequently revoked."""
        n = 0
        for a in self.anchors:
            if a.committed and a.committed_at > sim_time:
                if device_id not in a.flagged_sources:
                    a.flagged_sources = tuple(a.flagged_sources) + (device_id,)
                    n += 1
        return n

    def anchors_committed_at(self, sim_time: float) -> list[AnchorTx]:
        return sorted(
            (
                a
                for a in self.anchors
                if a.committed and a.committed_at is not None and a.committed_at <= sim_time
            ),
            key=lambda a: a.seq,
        )

    def total_ledger_bytes(self) -> int:
        return sum(a.ledger_bytes() for a in self.anchors if a.committed)
