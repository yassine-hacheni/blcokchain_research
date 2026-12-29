"""Metrics collector: offered/accepted/dropped records, anchors, queue and percentiles."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


def pct_summary(values: list[float]) -> dict:
    if not values:
        return {"mean": math.nan, "p50": math.nan, "p95": math.nan, "p99": math.nan}
    a = np.asarray(values, dtype=float)
    return {
        "mean": float(a.mean()),
        "p50": float(np.percentile(a, 50)),
        "p95": float(np.percentile(a, 95)),
        "p99": float(np.percentile(a, 99)),
        "std": float(a.std()),
    }


def time_average(samples: list[tuple[float, int]], t_start: float, t_end: float) -> float:
    """Time-weighted average of a step function given (time, value) samples."""
    if t_end <= t_start:
        return 0.0
    pts = sorted((float(t), float(v)) for t, v in samples)
    if not pts:
        return 0.0
    # value before first sample is taken as first sample's value
    total = 0.0
    cur_t = t_start
    cur_v = pts[0][1]
    for t, v in pts:
        if t <= t_start:
            cur_v = v
            continue
        if t >= t_end:
            total += cur_v * (t_end - cur_t)
            cur_t = t_end
            break
        total += cur_v * (t - cur_t)
        cur_t = t
        cur_v = v
    if cur_t < t_end:
        total += cur_v * (t_end - cur_t)
    return total / (t_end - t_start)


@dataclass
class MetricsCollector:
    warmup_s: float = 0.0
    accepted_times: list[float] = field(default_factory=list)
    offered_times: list[float] = field(default_factory=list)
    dropped_times: list[float] = field(default_factory=list)
    # per anchored record: (receive_time, commit_time - receive_time, proof_bytes)
    anchored_records: list[tuple[float, float, int]] = field(default_factory=list)
    anchor_latencies: list[float] = field(default_factory=list)  # commit - seal
    anchor_seal_times: list[float] = field(default_factory=list)
    ledger_bytes_total: int = 0
    n_anchors: int = 0
    n_failed_anchors: int = 0
    tx_attempts: int = 0
    tx_failed_attempts: int = 0
    unavailable_wait_s: float = 0.0
    tx_retries: int = 0

    def record_offered(self, sim_time: float) -> None:
        self.offered_times.append(float(sim_time))

    def record_dropped(self, sim_time: float) -> None:
        self.dropped_times.append(float(sim_time))

    def record_accepted(self, sim_time: float) -> None:
        self.accepted_times.append(float(sim_time))

    def record_anchor(self, anchor, records, receives, proof_sizes) -> None:
        self.tx_attempts += int(getattr(anchor, "attempts", 1))
        self.tx_failed_attempts += int(getattr(anchor, "failed_attempts", 0))
        self.tx_retries += max(0, int(getattr(anchor, "attempts", 1)) - 1)
        self.unavailable_wait_s += float(getattr(anchor, "unavailable_wait_s", 0.0))
        if not getattr(anchor, "committed", True):
            self.n_failed_anchors += 1
            return
        self.n_anchors += 1
        self.ledger_bytes_total += anchor.ledger_bytes()
        self.anchor_latencies.append(anchor.committed_at - anchor.sealed_at)
        self.anchor_seal_times.append(anchor.sealed_at)
        for rt, ps in zip(receives, proof_sizes):
            self.anchored_records.append((float(rt), anchor.committed_at - float(rt), int(ps)))

    def summary(self, duration_s: float) -> dict:
        post = [t for t in self.accepted_times if t >= self.warmup_s]
        offered_post = [t for t in self.offered_times if t >= self.warmup_s]
        dropped_post = [t for t in self.dropped_times if t >= self.warmup_s]
        span = max(duration_s - self.warmup_s, 1e-9)
        lat_post = [lat for (rt, lat, _ps) in self.anchored_records if rt >= self.warmup_s]
        proof_post = [ps for (rt, _lat, ps) in self.anchored_records if rt >= self.warmup_s]
        anch_lat_post = [
            lat for lat, st in zip(self.anchor_latencies, self.anchor_seal_times)
            if st >= self.warmup_s
        ]
        lat = pct_summary(lat_post)
        anch = pct_summary(anch_lat_post)
        return {
            "n_offered": len(self.offered_times),
            "n_offered_post_warmup": len(offered_post),
            "offered_rate_rec_s": len(offered_post) / span,
            "n_dropped": len(self.dropped_times),
            "n_dropped_post_warmup": len(dropped_post),
            "drop_rate": (len(dropped_post) / max(len(offered_post), 1)),
            "n_accepted": len(self.accepted_times),
            "n_accepted_post_warmup": len(post),
            "throughput_rec_s": len(post) / span,
            "latency_mean_s": lat["mean"],
            "latency_p50_s": lat["p50"],
            "latency_p95_s": lat["p95"],
            "latency_p99_s": lat["p99"],
            "latency_std_s": lat.get("std", math.nan),
            "anchor_latency_mean_s": anch["mean"],
            "anchor_latency_p50_s": anch["p50"],
            "anchor_latency_p95_s": anch["p95"],
            "proof_size_mean_bytes": float(np.mean(proof_post)) if proof_post else 0.0,
            "n_failed_anchors": self.n_failed_anchors,
            "ledger_tx_attempts": self.tx_attempts,
            "ledger_tx_retries": self.tx_retries,
            "ledger_failed_attempts": self.tx_failed_attempts,
            "ledger_unavailable_wait_s": self.unavailable_wait_s,
        }
