"""S3: combined anchoring + reputation-based revocation.

Devices submit records through the gateway (optionally queue-limited), a
subset becomes compromised and emits malicious records, some accepted records
are still pending when reputation revokes a device, ledger commits may be
delayed, and the auditor verifies anchored records.

Revocation policies compared:
  * anchor_all            — anchor all previously accepted records;
  * reject_pending        — remove the revoked device's open-batch pending
                            records before they are sealed/anchored;
  * anchor_mark_revoked   — anchor records but mark their source as
                            subsequently revoked (pending and in-flight anchors).

``pending at revocation`` = records accepted from the device that are not yet
part of a *committed* anchor at revocation time: records in the open batch
plus records already sealed in in-flight anchors whose commit is later.
"""
from __future__ import annotations

import math
import random

import numpy as np
import simpy

from src.attacks.injector import AttackInjector
from src.core.auditor import Auditor
from src.core.device import derive_seed_int
from src.core.offchain import OffchainStore
from src.metrics.collector import MetricsCollector, time_average
from src.metrics.trace import reputation_series, save_trace, throughput_series
from src.scenarios.common import (
    in_coordinated_window,
    make_devices,
    make_gateway,
    make_ledger,
    payload_rng,
    sensor_payload,
    submit_record,
    traffic_multiplier,
    traffic_rng,
)

NAN = math.nan
S3_POLICIES = ("anchor_all", "reject_pending", "anchor_mark_revoked")


def _attack_cfg(cfg: dict) -> dict:
    return cfg.get("attack", {}) or {}


def build_specs(cfg: dict, quick: bool = False) -> list[dict]:
    policies = list(cfg.get("policies", S3_POLICIES))
    if quick:
        policies = policies[:2] if len(policies) > 2 else policies
    seeds = list(cfg["seeds"])
    if quick:
        seeds = seeds[:2]
    specs = []
    for policy in policies:
        for s in seeds:
            specs.append({"policy": policy, "seed": int(s)})
    return specs


def run_one(cfg: dict, spec: dict) -> dict:
    seed = int(spec["seed"])
    policy = str(spec["policy"])
    if policy not in S3_POLICIES:
        raise ValueError(f"unknown S3 policy: {policy!r}")
    duration = float(cfg["duration_s"])
    warmup = float(cfg.get("warmup_s", 0))
    n_devices = int(cfg.get("num_devices", 100))
    lam_global = float(cfg.get("lambda_global", 50))
    lam_per = lam_global / n_devices
    window = float(cfg.get("timestamp_window_s", 30))
    attack = _attack_cfg(cfg)
    rep_cfg = cfg.get("reputation", {}) or {}
    batch_cfg = cfg.get("gateway_batch", {}) or {}
    audit_cfg = cfg.get("audit", {}) or {}

    env = simpy.Environment()
    ledger = make_ledger(cfg, seed)
    store = OffchainStore()
    collector = MetricsCollector(warmup_s=warmup)
    auditor = Auditor(ledger, store)
    leaf_device: dict[bytes, str] = {}
    accepted_records: list[dict] = []
    malicious_accepted = 0
    malicious_attempted = 0
    pending_decisions: dict[bytes, str] = {}  # leaf -> "rejected" (policy outcome)
    revocation_pending: dict[str, dict] = {}
    inflight_with_device: dict[str, int] = {}

    def on_revoke(device_id: str, t_rev: float, reason: str) -> None:
        # Open-batch pending records still held by the revoked device.
        open_leaves = [r.leaf for r in gateway.pending if r.device_id == device_id]
        rejected_leaves = [k for k, d in leaf_device.items() if d == device_id and k in gateway.pending_rejected_leaves]
        inflight_leaves = []
        for a in ledger.anchors:
            if a.committed and a.committed_at is not None and a.committed_at > t_rev:
                for r in gateway.anchor_records.get(a.seq, []):
                    if r.device_id == device_id:
                        inflight_leaves.append(r.leaf)
        all_pending = list(dict.fromkeys(open_leaves + rejected_leaves + inflight_leaves))
        revocation_pending[device_id] = {
            "t_rev": float(t_rev),
            "reason": reason,
            "open": len(open_leaves),
            "rejected": len(rejected_leaves),
            "inflight": len(inflight_leaves),
            "leaves": all_pending,
        }
        inflight_with_device[device_id] = len(inflight_leaves)

    def on_pending_decision(device_id: str, records, decision: str, t: float) -> None:
        for r in records:
            pending_decisions[r.leaf] = decision

    def on_seal(anchor, records, receives, proof_sizes):
        collector.record_anchor(anchor, records, receives, proof_sizes)

    gateway = make_gateway(
        cfg, ledger, store, env, seed,
        batch_size=int(batch_cfg.get("batch_size", 50)),
        interval_s=float(batch_cfg.get("interval_s", 15)),
        overrides={
            "timestamp_window_s": window,
            "anchor_median_s": float(cfg.get("anchor_latency", {}).get("median_s", 0.8)),
            "anchor_sigma": float(cfg.get("anchor_latency", {}).get("sigma", 0.5)),
            "reputation_enabled": True,
            "alpha": float(rep_cfg.get("alpha", 0.9)),
            "tau": float(rep_cfg.get("tau", 0.7)),
            "reputation_method": str(rep_cfg.get("method", "ewma")),
            "sliding_window_size": int(rep_cfg.get("sliding_window_size", 20)),
            "severity_weights": rep_cfg.get("severity_weights"),
            "adaptive_tau": bool(rep_cfg.get("adaptive_tau", False)),
            "adaptive_tau_k": float(rep_cfg.get("adaptive_tau_k", 2.0)),
            "adaptive_tau_min": float(rep_cfg.get("adaptive_tau_min", 0.3)),
            "adaptive_tau_max": float(rep_cfg.get("adaptive_tau_max", 0.9)),
            "revocation_policy": policy,
            "on_revoke": on_revoke,
            "on_seal": on_seal,
            "on_pending_decision": on_pending_decision,
        },
    )
    gateway.start()
    devices = make_devices(n_devices, seed, ledger)
    device_ids = [d.device_id for d in devices]
    for d in devices:
        gateway.reputation.setdefault(d.device_id, 1.0)
        gateway.reputation_history.setdefault(d.device_id, [(0.0, 1.0)])
    injector = AttackInjector(seed)

    count = attack.get("compromise_count")
    if count is None:
        frac = float(attack.get("compromise_fraction", 0.02))
        count = max(1, int(round(frac * n_devices))) if frac > 0 else 0
    count = int(count)
    lo, hi = cfg.get("compromise_time_range_s", [0.2 * duration, 0.5 * duration])
    hi = min(float(hi), max(float(lo), duration - 10.0))
    plan = injector.choose_compromised_plan(device_ids, count, float(lo), hi)
    for dev, tc in plan:
        injector.record_compromise(dev, tc)
    comp_times = {dev: tc for dev, tc in plan}
    compromised_ids = [dev for dev, _ in plan]

    violation_prob = float(attack.get("violation_prob", 0.25))
    on_s = float(attack.get("intermittent_on_s", 0.0) or 0.0)
    off_s = float(attack.get("intermittent_off_s", 0.0) or 0.0)
    coordinated = bool(attack.get("coordinated", False))
    benign_p = float(cfg.get("benign_violation_prob", 0.01))

    def attack_active(dev_id: str, now: float) -> bool:
        tc = comp_times.get(dev_id)
        if tc is None or now < tc:
            return False
        if on_s > 0 or off_s > 0:
            period = max(on_s + off_s, 1e-9)
            if ((now - tc) % period) >= on_s:
                return False
        if coordinated and not in_coordinated_window(
            now,
            float(attack.get("coordination_period_s", 60.0)),
            float(attack.get("coordination_window_s", 10.0)),
        ):
            return False
        return True

    def make_cb(record, malicious: bool, emit_time: float):
        dev_id = record.device_id

        def cb(rec, res, t_enq, t_start, t_finish):
            if not res.accepted:
                return
            collector.record_accepted(t_finish)
            accepted_records.append({
                "leaf": rec.leaf, "device_id": dev_id,
                "t_accept": float(t_finish), "emit_time": float(emit_time),
                "malicious": malicious,
            })

        return cb

    def drop_cb(record, t_drop):
        collector.record_dropped(t_drop)

    def emit_record(record, now, malicious=False, vtype=None):
        leaf_device[record.leaf] = record.device_id
        if malicious:
            nonlocal malicious_attempted
            injector.record_malicious(record.device_id, now, vtype)
            malicious_attempted += 1
        collector.record_offered(now)
        yield from submit_record(env, gateway, record, make_cb(record, malicious, now), drop_cb)

    def device_proc(device):
        rng_t = traffic_rng(seed, device.device_id)
        rng_p = payload_rng(seed, device.device_id)
        rng_a = random.Random(derive_seed_int(seed, f"anomaly:{device.device_id}"))
        while True:
            mult = traffic_multiplier(cfg, env.now)
            yield env.timeout(rng_t.expovariate(lam_per * mult))
            if env.now >= duration:
                return
            now = env.now
            if attack_active(device.device_id, now):
                vtype = injector.choose_violation(violation_prob)
                if vtype == "timestamp":
                    off = (window + 5.0) if rng_p.random() < 0.5 else -(window + 5.0)
                    rec = device.make_record(
                        now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
                        timestamp_offset=off,
                    )
                    yield from emit_record(rec, now, True, vtype)
                elif vtype == "counter_gap":
                    rec = device.make_record(
                        now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
                        counter_delta=rng_p.choice([2, 3]),
                    )
                    yield from emit_record(rec, now, True, vtype)
                elif vtype == "policy":
                    rec = device.make_record(now, payload=b"POLICY:out_of_range_value")
                    yield from emit_record(rec, now, True, vtype)
                elif vtype == "burst":
                    for _ in range(8):
                        rec = device.make_record(
                            now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                        )
                        yield from emit_record(rec, now, True, vtype)
                else:
                    rec = device.make_record(
                        now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                    )
                    yield from emit_record(rec, now, True, vtype)
            else:
                if rng_a.random() < benign_p:
                    kind = rng_a.choice(["skew", "loss"])
                    if kind == "skew":
                        off = (window + 5.0) if rng_p.random() < 0.5 else -(window + 5.0)
                        rec = device.make_record(
                            now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
                            timestamp_offset=off,
                        )
                        yield from emit_record(rec, now, False, None)
                    else:
                        device.make_record(
                            now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                        )
                else:
                    rec = device.make_record(
                        now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                    )
                    yield from emit_record(rec, now, False, None)

    def audit_proc():
        period = float(audit_cfg.get("period_s", 30.0))
        while env.now + period <= duration:
            yield env.timeout(period)
            anchors = ledger.anchors_committed_at(env.now)
            if anchors:
                auditor.audit_full(anchors)

    for d in devices:
        env.process(device_proc(d))
    if float(audit_cfg.get("period_s", 30.0)) > 0:
        env.process(audit_proc())
    env.run(until=duration)
    gateway.flush(duration)

    # Final full integrity verification of all committed anchors.
    final_audit = auditor.audit_full(ledger.anchors_committed_at(duration))

    # classify accepted malicious records before revocation
    for rec in accepted_records:
        if not rec["malicious"]:
            continue
        t_rev = gateway.revoked_at.get(rec["device_id"])
        if t_rev is None or rec["t_accept"] <= t_rev + 1e-12:
            malicious_accepted += 1

    # classify pending-at-revocation leaves for compromised devices
    leaf_anchor: dict[bytes, object] = {}
    for a in ledger.anchors:
        for lk in a.leaf_keys:
            leaf_anchor[lk] = a
    pending_at_rev = 0
    pending_anchored = pending_rejected = pending_marked = pending_failed = 0
    for dev_id, info in revocation_pending.items():
        if dev_id not in comp_times:
            continue
        for leaf in info["leaves"]:
            pending_at_rev += 1
            if leaf in pending_decisions and pending_decisions[leaf] == "rejected":
                pending_rejected += 1
                continue
            anchor = leaf_anchor.get(leaf)
            if anchor is None:
                pending_failed += 1
            elif not getattr(anchor, "committed", True):
                pending_failed += 1
            elif dev_id in getattr(anchor, "flagged_sources", ()):
                pending_marked += 1
            else:
                pending_anchored += 1

    revoked_comp = [d for d in compromised_ids if d in gateway.revoked_at]
    windows = [gateway.revoked_at[d] - comp_times[d] for d in revoked_comp]
    detected = int(len(revoked_comp) > 0) if compromised_ids else 0
    damage_window = float(np.median(windows)) if windows else NAN
    benign_ids = [d for d in device_ids if d not in comp_times]
    fp_devices = sum(1 for d in benign_ids if d in gateway.quarantined)
    summary = collector.summary(duration)
    accepted = int(gateway.stats["accepted"])
    submitted = int(gateway.stats["submitted"])

    # ledger commit delay during attacks vs overall
    committed = [a for a in ledger.anchors if getattr(a, "committed", True)]
    lat_all = [a.committed_at - a.sealed_at for a in committed if a.committed_at is not None]
    if compromised_ids and revoked_comp:
        t_lo = min(comp_times[d] for d in compromised_ids)
        t_hi = max(gateway.revoked_at[d] for d in revoked_comp)
        lat_attack = [
            a.committed_at - a.sealed_at for a in committed
            if a.committed_at is not None and t_lo <= a.sealed_at <= t_hi
        ]
    else:
        lat_attack = []

    waits_post = [w for t, w in gateway.queue_wait_events if t >= warmup]
    row = {
        "subscenario": "s3",
        "policy": policy,
        "seed": seed,
        "duration_s": duration,
        "n_devices": n_devices,
        "lambda_global": lam_global,
        "traffic_pattern": str(cfg.get("traffic_pattern", "constant")),
        "n_compromised_devices": len(compromised_ids),
        "n_compromised_revoked": len(revoked_comp),
        "compromised_revocation_rate": (len(revoked_comp) / max(len(compromised_ids), 1)) if compromised_ids else NAN,
        "detected": detected,
        "t_compromise_s": min(comp_times.values()) if comp_times else NAN,
        "t_revoke_first_s": min((gateway.revoked_at[d] for d in revoked_comp), default=NAN),
        "t_revoke_last_s": max((gateway.revoked_at[d] for d in revoked_comp), default=NAN),
        "compromise_to_revocation_median_s": damage_window,
        "compromise_to_detection_s": damage_window,
        "damage_window_s": damage_window,
        "malicious_attempted": int(malicious_attempted),
        "malicious_accepted_before_revocation": int(malicious_accepted),
        "malicious_accepted": int(malicious_accepted),
        "malicious_accepted_rate": malicious_accepted / max(malicious_attempted, 1),
        "pending_at_revocation": int(pending_at_rev),
        "pending_anchored": int(pending_anchored),
        "pending_rejected": int(pending_rejected),
        "pending_marked": int(pending_marked),
        "pending_failed_anchor": int(pending_failed),
        "pending_inflight_at_revocation": int(sum(
            info.get("inflight", 0) for d, info in revocation_pending.items() if d in comp_times
        )),
        "pending_open_at_revocation": int(sum(
            info.get("open", 0) for d, info in revocation_pending.items() if d in comp_times
        )),
        "fp_devices": int(fp_devices),
        "fp_rate": fp_devices / max(len(benign_ids), 1),
        "n_revoked_total": int(len(gateway.quarantined)),
        "n_accepted": accepted,
        "n_submitted": submitted,
        "n_offered": int(summary["n_offered"]),
        "n_dropped": int(summary["n_dropped"]),
        "accepted_ratio": accepted / max(submitted, 1),
        "throughput_rec_s": float(summary["throughput_rec_s"]),
        "offered_rate_rec_s": float(summary["offered_rate_rec_s"]),
        "queue_dropped": int(summary["n_dropped"]),
        "queue_overflows": int(gateway.stats["rejected_queue_full"]),
        "queue_wait_mean_s": float(np.mean(waits_post)) if waits_post else 0.0,
        "queue_len_mean": time_average(gateway.queue_samples, warmup, duration) if gateway.queueing_enabled else 0.0,
        "n_anchors": int(len(committed)),
        "n_failed_anchors": int(summary["n_failed_anchors"]),
        "records_anchored": int(sum(a.n_records for a in committed)),
        "ledger_commit_latency_median_s": float(np.median(lat_all)) if lat_all else NAN,
        "ledger_commit_latency_during_attack_median_s": float(np.median(lat_attack)) if lat_attack else NAN,
        "ledger_tx_retries": int(summary["ledger_tx_retries"]),
        "ledger_failed_attempts": int(summary["ledger_failed_attempts"]),
        "ledger_unavailable_wait_s": float(summary["ledger_unavailable_wait_s"]),
        "integrity_checks": int(auditor.n_audits),
        "integrity_records_checked": int(auditor.total_records_checked),
        "integrity_proofs_checked": int(auditor.total_proofs_checked),
        "integrity_anomalies": int(1 if final_audit.detected else 0),
        "integrity_ok": int(0 if final_audit.detected else 1),
        "audit_cpu_ms": auditor.total_audit_cpu_s * 1000.0,
        "final_audit_detected": int(final_audit.detected),
    }
    trace_devices = list(compromised_ids) + [d for d in benign_ids if d in gateway.quarantined]
    save_trace(
        cfg,
        f"s3_{policy}_s{seed}",
        queue=gateway.queue_samples,
        throughput=throughput_series(collector.accepted_times),
        reputation=reputation_series(gateway.reputation_history, trace_devices),
    )
    return row
