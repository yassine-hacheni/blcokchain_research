"""S1 (P1/RQ1): batch size B x interval T trade-off.

Improvements over the initial simulator:
  * finite gateway capacity / input queue (``gateway`` config section);
  * configurable simulated ledger (latency profiles, failures/retries,
    downtime, time-varying latency);
  * tamper scenarios: pre_anchoring, historical, multiple, selective, repeated;
  * audit strategies: hybrid (verify after commit + periodic full),
    verify_after_commit, periodic_full, random_sampling, on_demand;
  * audit workload / detection-rate / detection-delay instrumentation and
    separation of commit time, audit polling time and detection time.

Ground truth labels (tamper events) come from the injector, never from the
gateway/auditor logs.  S1-b baseline (no anchoring) can never detect tampering:
detection rate 0, delay censored/infinite.
"""
from __future__ import annotations

import math
import random

import simpy

from src.attacks.injector import AttackInjector
from src.core.auditor import Auditor
from src.core.device import derive_seed_int
from src.core.offchain import OffchainStore
from src.metrics.collector import MetricsCollector, pct_summary, time_average
from src.metrics.trace import save_trace, throughput_series
from src.scenarios.common import (
    lognormal_rng,
    make_devices,
    make_gateway,
    make_ledger,
    payload_rng,
    sensor_payload,
    submit_record,
    traffic_multiplier,
    traffic_rng,
)

AUDIT_STRATEGIES = (
    "hybrid",
    "verify_after_commit",
    "periodic_full",
    "random_sampling",
    "on_demand",
)
TAMPER_SCENARIOS = (
    "pre_anchoring",
    "historical",
    "multiple",
    "selective",
    "repeated",
)


def _audit_cfg(cfg: dict) -> dict:
    return cfg.get("audit", {}) or {}


def _tamper_cfg(cfg: dict) -> dict:
    return cfg.get("tamper", {}) or {}


def build_specs(cfg: dict, quick: bool = False) -> list[dict]:
    batch_sizes = [10, 100] if quick else list(cfg["batch_sizes"])
    intervals = [5, 30] if quick else list(cfg["intervals_s"])
    lambdas = list(cfg.get("lambda_levels", [cfg.get("lambda_global", 50)]))
    if quick:
        lambdas = lambdas[:1]
    seeds = list(cfg["seeds"])
    audit_variants = cfg.get("audit_strategies")
    tamper_variants = cfg.get("tamper_scenarios")
    audit_list = list(audit_variants) if audit_variants else [None]
    tamper_list = list(tamper_variants) if tamper_variants else [None]
    specs = []
    for lam in lambdas:
        for b in batch_sizes:
            for t in intervals:
                for a_strat in audit_list:
                    for t_strat in tamper_list:
                        for s in seeds:
                            spec = {
                                "batch_size": int(b), "interval_s": float(t),
                                "lambda_global": float(lam), "seed": int(s), "baseline": False,
                            }
                            if a_strat is not None:
                                spec["audit_strategy"] = a_strat
                            if t_strat is not None:
                                spec["tamper_scenario"] = t_strat
                            specs.append(spec)
        if cfg.get("include_baseline", True) and not (audit_variants or tamper_variants):
            for s in seeds:
                specs.append({
                    "batch_size": 0, "interval_s": 0.0,
                    "lambda_global": float(lam), "seed": int(s), "baseline": True,
                })
    return specs


def run_one(cfg: dict, spec: dict) -> dict:
    seed = int(spec["seed"])
    duration = float(cfg["duration_s"])
    warmup = float(cfg.get("warmup_s", 0))
    n_devices = int(cfg.get("num_devices", 100))
    lam_global = float(spec["lambda_global"])
    baseline = bool(spec.get("baseline", False))
    batch_size = int(spec["batch_size"]) if not baseline else 10**9
    interval = float(spec["interval_s"]) if not baseline else None
    anchor_cfg = cfg.get("anchor_latency", {}) or {}

    audit_cfg = _audit_cfg(cfg)
    tamper_cfg = _tamper_cfg(cfg)
    audit_strategy = str(
        spec.get("audit_strategy")
        or audit_cfg.get("strategy")
        or cfg.get("audit_strategy", "hybrid")
    )
    if audit_strategy not in AUDIT_STRATEGIES:
        raise ValueError(f"unknown audit strategy: {audit_strategy!r}")
    tamper_scenario = str(
        spec.get("tamper_scenario")
        or tamper_cfg.get("scenario")
        or cfg.get("tamper_scenario", "pre_anchoring")
    )
    if tamper_scenario not in TAMPER_SCENARIOS:
        raise ValueError(f"unknown tamper scenario: {tamper_scenario!r}")
    audit_period = float(audit_cfg.get("period_s", cfg.get("audit_period_s", 10)))
    sample_fraction = float(audit_cfg.get("sample_fraction", cfg.get("sample_fraction", 0.1)))
    on_demand_times = audit_cfg.get("on_demand_times_s", cfg.get("on_demand_times_s"))
    if on_demand_times is None:
        on_demand_times = [0.8 * duration]
    tamper_fields = list(tamper_cfg.get("fields", cfg.get("tamper_fields", ["payload"])))
    n_tamper_records = int(tamper_cfg.get("n_records", cfg.get("tamper_n_records", 3)))
    n_tamper_events = int(tamper_cfg.get("n_events", cfg.get("tamper_n_events", 3)))

    env = simpy.Environment()
    ledger = make_ledger(cfg, seed)
    store = OffchainStore()
    collector = MetricsCollector(warmup_s=warmup)

    def on_seal(anchor, records, receives, proof_sizes):
        collector.record_anchor(anchor, records, receives, proof_sizes)

    gateway = make_gateway(
        cfg, ledger, store, env, seed,
        batch_size=batch_size, interval_s=interval,
        overrides={
            "anchor_median_s": float(anchor_cfg.get("median_s", 0.8)),
            "anchor_sigma": float(anchor_cfg.get("sigma", 0.5)),
            "enable_anchoring": not baseline,
            "on_seal": on_seal,
        },
    )
    gateway.start()
    devices = make_devices(n_devices, seed, ledger)
    auditor = Auditor(ledger, store)
    injector = AttackInjector(seed)
    frac = cfg.get("tamper_time_range_fraction", [0.3, 0.7])
    state = {
        "detection_time": math.nan,
        "tamper_at": math.nan,
        "detected_batch": math.nan,
        "n_tamper_events": 0,
        "n_tampered_records": 0,
        "tampered_leaves": [],
        "tamper_anchored_flags": [],
        "stop": False,
    }
    sample_rng = lognormal_rng(seed, "audit-sampling")
    tamper_rng = random.Random(derive_seed_int(seed, "tamper-targets"))

    def _detect(t_detect: float, batch_seq: int | None) -> None:
        if math.isnan(state["detection_time"]):
            state["detection_time"] = float(t_detect)
            state["detected_batch"] = float(batch_seq) if batch_seq is not None else math.nan
            state["stop"] = True

    def _sealed_and_committed_leaf_keys(now: float) -> list[bytes]:
        keys: list[bytes] = []
        for a in ledger.anchors_committed_at(now):
            keys.extend(a.leaf_keys)
        return keys

    # -- tampering ---------------------------------------------------------
    seen_tampered: set[str] = set()

    def _inject_at(now: float, strategy: str) -> tuple[int, int]:
        leaves = store.leaves_in_order
        if not leaves:
            return 0, 0
        anchored = _sealed_and_committed_leaf_keys(now)
        pending_leaves = [r.leaf for r in gateway.pending if r.leaf in set(leaves)]
        n_events = 0
        n_records = 0
        if strategy == "pre_anchoring":
            # target the most recent record (typically still in the open batch)
            targets = [leaves[-1]]
            field = tamper_fields[0]
            for leaf in targets:
                ev = injector.tamper_leaf(store, leaf, now, field=field)
                if ev is not None:
                    n_events += 1
                    n_records += 1
        elif strategy == "historical":
            pool = anchored if anchored else leaves
            target = tamper_rng.choice(pool)
            field = tamper_rng.choice(tamper_fields)
            ev = injector.tamper_leaf(store, target, now, field=field,
                                      detail=f"historical_{field}_modified_in_store")
            if ev is not None:
                n_events += 1
                n_records += 1
        elif strategy == "multiple":
            pool = list(leaves)
            k = min(len(pool), max(1, n_tamper_records))
            targets = tamper_rng.sample(pool, k)
            for leaf in targets:
                field = tamper_rng.choice(tamper_fields)
                ev = injector.tamper_leaf(store, leaf, now, field=field)
                if ev is not None:
                    n_events += 1
                    n_records += 1
        elif strategy == "selective":
            pool = pending_leaves if pending_leaves else leaves
            target = pool[-1] if tamper_rng.random() < 0.5 else tamper_rng.choice(pool)
            field = tamper_rng.choice(tamper_fields)
            ev = injector.tamper_leaf(store, target, now, field=field,
                                      detail=f"selective_{field}_modified_in_store")
            if ev is not None:
                n_events += 1
                n_records += 1
        elif strategy == "repeated":
            # one or more records at each scheduled instant, avoiding already tampered keys
            fresh = [k for k in leaves if k.hex() not in seen_tampered]
            if not fresh:
                fresh = [leaves[-1]]
            target = tamper_rng.choice(fresh)
            field = tamper_rng.choice(tamper_fields)
            ev = injector.tamper_leaf(store, target, now, field=field,
                                      detail=f"repeated_{field}_modified_in_store")
            if ev is not None:
                n_events += 1
                n_records += 1
        return n_events, n_records

    def tamper_proc():
        if tamper_scenario == "repeated":
            times = injector.choose_tamper_times(
                duration, float(frac[0]), float(frac[1]), n_tamper_events
            )
        else:
            times = [injector.choose_tamper_time(duration, float(frac[0]), float(frac[1]))]
        last = 0.0
        for t_time in times:
            yield env.timeout(max(0.0, t_time - last))
            last = t_time
            ev_n, rec_n = _inject_at(env.now, tamper_scenario)
            if ev_n:
                if math.isnan(state["tamper_at"]):
                    state["tamper_at"] = float(env.now)
                state["n_tamper_events"] += ev_n
                state["n_tampered_records"] += rec_n
                if env.now >= 0:
                    for e in injector.tamper_events()[-ev_n:]:
                        if e.leaf_hex:
                            seen_tampered.add(e.leaf_hex)
                    state["tampered_leaves"] = sorted(seen_tampered)

    # -- audit triggers ----------------------------------------------------
    def audit_periodic_proc():
        if baseline:
            return
        if audit_strategy in ("verify_after_commit", "on_demand"):
            return
        while env.now < duration:
            yield env.timeout(audit_period)
            anchors = ledger.anchors_committed_at(env.now)
            if not anchors:
                continue
            if audit_strategy == "random_sampling":
                out = auditor.audit_sampling(anchors, sample_rng, sample_fraction)
            else:  # periodic_full or hybrid periodic component
                out = auditor.audit_full(anchors)
            if out.detected:
                _detect(env.now, out.batch_seq)

    def on_demand_proc():
        if baseline or audit_strategy != "on_demand":
            return
        times = sorted(float(t) for t in on_demand_times)
        for t_req in times:
            if t_req > env.now:
                yield env.timeout(t_req - env.now)
            if t_req > duration:
                return
            anchors = ledger.anchors_committed_at(env.now)
            if not anchors:
                continue
            out = auditor.audit_full(anchors)
            if out.detected:
                _detect(env.now, out.batch_seq)

    def verify_on_commit_proc(anchor):
        if not anchor.committed or anchor.committed_at is None:
            return
        delay = max(0.0, float(anchor.committed_at) - env.now)
        if delay > 0:
            yield env.timeout(delay)
        if env.now > duration + 1e-9:
            return
        out = auditor.audit_full([anchor])
        if out.detected:
            _detect(float(anchor.committed_at), out.batch_seq)

    if audit_strategy in ("verify_after_commit", "hybrid") and not baseline:
        _base_on_seal = gateway.on_seal

        def _on_seal_with_verify(anchor, records, receives, proof_sizes):
            if _base_on_seal:
                _base_on_seal(anchor, records, receives, proof_sizes)
            env.process(verify_on_commit_proc(anchor))

        gateway.on_seal = _on_seal_with_verify

    lam_per = lam_global / n_devices

    def device_proc(device):
        rng_t = traffic_rng(seed, device.device_id)
        rng_p = payload_rng(seed, device.device_id)
        while True:
            mult = traffic_multiplier(cfg, env.now)
            yield env.timeout(rng_t.expovariate(lam_per * mult))
            if env.now >= duration:
                return
            rec = device.make_record(
                env.now,
                payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
            )
            collector.record_offered(env.now)

            def _on_result(record, res, t_enq, t_start, t_finish):
                if res.accepted:
                    collector.record_accepted(t_finish)

            def _on_drop(record, t_drop):
                collector.record_dropped(t_drop)

            yield from submit_record(env, gateway, rec, _on_result, _on_drop)

    for d in devices:
        env.process(device_proc(d))
    env.process(tamper_proc())
    env.process(audit_periodic_proc())
    env.process(on_demand_proc())
    env.run(until=duration)

    if not baseline:
        gateway.flush(duration)  # anchor the final partial batch

    summary = collector.summary(duration)
    n_acc = max(summary["n_accepted"], 1)
    sign_cpu = sum(d.sign_cpu_s for d in devices)
    cpu_per_record_ms = (sign_cpu + gateway.cpu_s) / n_acc * 1000.0
    detected = not math.isnan(state["detection_time"])
    span = max(duration - warmup, 1e-9)

    # queue metrics (post-warmup wait times, time-averaged queue length)
    waits_post = [w for t, w in gateway.queue_wait_events if t >= warmup]
    qw = pct_summary(waits_post)
    queue_len_mean = (
        time_average(gateway.queue_samples, warmup, duration)
        if gateway.queueing_enabled else 0.0
    )
    queue_len_max = max((v for t, v in gateway.queue_samples if t >= warmup), default=0)
    enq_post = gateway.stats["enqueued"]

    # audit metrics
    audit_records = auditor.total_records_checked
    audit_proofs = auditor.total_proofs_checked
    audit_cpu_ms = auditor.total_audit_cpu_s * 1000.0

    row = {
        "batch_size": int(spec["batch_size"]),
        "interval_s": float(spec["interval_s"]),
        "lambda_global": lam_global,
        "seed": seed,
        "baseline": int(baseline),
        "duration_s": duration,
        "warmup_s": warmup,
        "audit_strategy": audit_strategy,
        "tamper_scenario": tamper_scenario,
        "traffic_pattern": str(cfg.get("traffic_pattern", "constant")),
        "queueing": int(gateway.queueing_enabled),
        "gateway_service_rate_rec_s": (
            float(gateway.service_rate_rec_s) if gateway.service_rate_rec_s is not None else math.nan
        ),
        "queue_capacity": (
            int(gateway.queue_capacity) if gateway.queue_capacity is not None else -1
        ),
        **summary,
        "queue_wait_mean_s": qw["mean"],
        "queue_wait_p50_s": qw["p50"],
        "queue_wait_p95_s": qw["p95"],
        "queue_wait_p99_s": qw["p99"],
        "queue_len_mean": queue_len_mean,
        "queue_len_max": float(queue_len_max),
        "queue_overflows": int(gateway.stats["rejected_queue_full"]),
        "queue_dropped": int(summary["n_dropped"]),
        "queue_retries": int(gateway.queue_retries),
        "queue_dropped_no_retry": int(gateway.stats.get("dropped_no_retry", 0)),
        "queue_overflow_rate": (
            gateway.stats["rejected_queue_full"] / max(enq_post + gateway.stats["rejected_queue_full"], 1)
        ) if gateway.queueing_enabled else 0.0,
        "queue_len_end": int(gateway.queue_len),
        "n_anchors": collector.n_anchors,
        "n_failed_anchors": collector.n_failed_anchors,
        "ledger_tx_attempts": collector.tx_attempts,
        "ledger_tx_retries": collector.tx_retries,
        "ledger_failed_attempts": collector.tx_failed_attempts,
        "ledger_unavailable_wait_s": collector.unavailable_wait_s,
        "ledger_bytes_per_record": (collector.ledger_bytes_total / n_acc) if not baseline else 0.0,
        "offchain_bytes_per_record": store.total_bytes() / n_acc,
        "cpu_per_record_ms": cpu_per_record_ms,
        "sign_cpu_s": sign_cpu,
        "verify_cpu_s": gateway.verify_cpu_s,
        "merkle_cpu_s": gateway.merkle_cpu_s,
        "audit_cpu_ms": audit_cpu_ms,
        "audit_n_runs": auditor.n_audits,
        "audit_batches_checked": auditor.total_batches_checked,
        "audit_records_checked": audit_records,
        "audit_proofs_checked": audit_proofs,
        "audit_workload_records_per_s": audit_records / span,
        "audit_records_checked_per_audit": (
            audit_records / auditor.n_audits if auditor.n_audits else 0.0
        ),
        "detected": int(detected),
        "detection_delay_s": (state["detection_time"] - state["tamper_at"]) if detected else math.nan,
        "tamper_time_s": state["tamper_at"],
        "detection_time_s": state["detection_time"],
        "detected_batch_seq": state["detected_batch"],
        "n_tamper_events": int(state["n_tamper_events"]),
        "n_tampered_records": int(state["n_tampered_records"]),
        "n_ground_truth_tamper_labels": len(injector.tamper_events()),
        "rejected_signature": gateway.stats["rejected_signature"],
        "rejected_replay": gateway.stats["rejected_replay"],
        "rejected_stale": gateway.stats["rejected_stale"],
    }
    save_trace(
        cfg,
        f"s1_B{batch_size}_T{interval}_lam{lam_global}_a{audit_strategy}_t{tamper_scenario}_s{seed}",
        queue=gateway.queue_samples,
        throughput=throughput_series(collector.accepted_times),
    )
    return row
