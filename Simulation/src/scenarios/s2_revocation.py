"""S2 (P2/RQ3): damage window W, revocation comparison and attack profiles.

Revocation strategies are compared under the same ground-truth labels and a
shared observed-violation signal:

  * manual   — operator response after an alert threshold is reached; delay
    drawn from LogNormal (profiles: normal / delayed / missed response);
  * periodic — at each rotation tick P, devices whose accumulated violation
    severity since the last tick reaches the threshold are revoked (benign
    devices with anomalies can therefore be flagged: false positives are no
    longer zero by construction);
  * reputation — EWMA (baseline) or sliding-window score; quarantine when
    the score falls below tau (fixed or adaptive).

Attack profiles: multiple compromised devices, intermittent behaviour,
gradual ramp-up, low intensity, different start times, coordinated windows.
Ground-truth labels come from the injector, never from gateway logs.
"""
from __future__ import annotations

import math
import random

import numpy as np
import simpy

from src.attacks.injector import AttackInjector
from src.core.device import derive_seed_int
from src.core.offchain import OffchainStore
from src.metrics.collector import MetricsCollector
from src.metrics.trace import reputation_series, save_trace, throughput_series
from src.scenarios.common import (
    in_coordinated_window,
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

NAN = math.nan


def _flatten_subcfg(sub_cfg: dict) -> dict:
    intermittent = sub_cfg.get("intermittent") or {}
    gradual = sub_cfg.get("gradual") or {}
    coordinated = sub_cfg.get("coordinated")
    if isinstance(coordinated, dict):
        coord_on = True
        coord_cfg = coordinated
    else:
        coord_on = bool(coordinated)
        coord_cfg = {}
    return {
        "violation_prob": float(sub_cfg.get("violation_prob", 0.0)),
        "benign_violation_prob": float(sub_cfg.get("benign_violation_prob", 0.01)),
        "compromised": bool(sub_cfg.get("compromised", True)),
        "compromise_fraction": sub_cfg.get("compromise_fraction"),
        "compromise_count": sub_cfg.get("compromise_count"),
        "intermittent_on_s": float(intermittent.get("on_s", 0.0)),
        "intermittent_off_s": float(intermittent.get("off_s", 0.0)),
        "gradual_ramp_s": float(gradual.get("ramp_s", 0.0)),
        "gradual_start_prob": float(gradual.get("start_prob", 0.02)),
        "coordinated": coord_on,
        "coordination_period_s": float(coord_cfg.get("period_s", 60.0)),
        "coordination_window_s": float(coord_cfg.get("window_s", 10.0)),
        "coordination_boost_prob": float(coord_cfg.get("boost_prob", 0.0)),
    }


def _strategy_specs(cfg: dict, subscenario: str, quick: bool) -> list[dict]:
    fairness = cfg.get("fairness", {}) or {}
    alert_threshold = float(fairness.get("alert_threshold", 3.0))
    alert_window = float(fairness.get("alert_window_s", 300.0))
    manual = cfg.get("manual", {}) or {}
    profiles = manual.get("profiles")
    if not profiles:
        profiles = {
            "normal": {
                "mean_delay_s": float(manual.get("mean_delay_s", 300)),
                "sigma": float(manual.get("sigma", 0.5)),
                "miss_prob": float(manual.get("miss_prob", 0.0)),
            }
        }
    out: list[dict] = []
    for prof_name, pcfg in profiles.items():
        if quick and prof_name != "normal":
            continue
        out.append({
            "strategy": "manual", "method": "manual",
            "alpha": NAN, "tau": NAN, "periodic_s": 0.0,
            "manual_profile": prof_name,
            "manual_mean_delay_s": float(pcfg.get("mean_delay_s", 300)),
            "manual_sigma": float(pcfg.get("sigma", 0.5)),
            "manual_miss_prob": float(pcfg.get("miss_prob", 0.0)),
            "alert_threshold": alert_threshold,
            "alert_window_s": alert_window,
        })
    if quick:
        out.append({
            "strategy": "periodic", "method": "periodic", "alpha": NAN, "tau": NAN,
            "periodic_s": 60.0, "alert_threshold": alert_threshold,
            "alert_window_s": 60.0,
        })
        for tau in (0.5, 0.7):
            out.append({
                "strategy": "reputation", "method": "ewma", "alpha": 0.9, "tau": tau,
                "periodic_s": 0.0, "alert_threshold": NAN, "alert_window_s": NAN,
            })
        return out
    for p in cfg.get("periodic_s", [60, 300]):
        out.append({
            "strategy": "periodic", "method": "periodic", "alpha": NAN, "tau": NAN,
            "periodic_s": float(p), "alert_threshold": alert_threshold,
            "alert_window_s": float(p),
        })
    rep = cfg.get("reputation", {}) or {}
    methods = list(rep.get("methods", ["ewma"]))
    alphas = [0.9] if subscenario == "s2d" else list(rep.get("alphas", [0.8, 0.9, 0.95]))
    taus = list(rep.get("taus", [0.5, 0.6, 0.7, 0.8]))
    window_size = int(rep.get("sliding_window_size", 20))
    tau_modes = list(rep.get("tau_modes", ["fixed"]))
    for method in methods:
        if method == "sliding_window":
            for t in taus:
                for tm in tau_modes:
                    if tm == "adaptive" and t != taus[0]:
                        continue  # adaptive threshold ignores tau
                    out.append({
                        "strategy": "reputation", "method": "sliding_window",
                        "alpha": float(rep.get("alpha_for_window", 0.9)),
                        "tau": NAN if tm == "adaptive" else float(t), "periodic_s": 0.0,
                        "window_size": window_size,
                        "tau_mode": tm, "adaptive_tau": tm == "adaptive",
                        "alert_threshold": NAN, "alert_window_s": NAN,
                    })
        else:
            for a in alphas:
                for t in taus:
                    for tm in tau_modes:
                        if tm == "adaptive" and t != taus[0]:
                            continue  # adaptive threshold ignores tau
                        out.append({
                            "strategy": "reputation", "method": "ewma",
                            "alpha": float(a), "tau": NAN if tm == "adaptive" else float(t), "periodic_s": 0.0,
                            "tau_mode": tm, "adaptive_tau": tm == "adaptive",
                            "alert_threshold": NAN, "alert_window_s": NAN,
                        })
    return out


def build_specs(cfg: dict, quick: bool = False) -> list[dict]:
    subs = cfg.get("subscenarios", {})
    if quick:
        keep = [k for k in subs if k in ("s2a", "s2c", "s2d")]
        if not keep:
            keep = list(subs.keys())[:4]
        subs = {k: subs[k] for k in keep}
    specs = []
    for sub_name, sub_cfg in subs.items():
        flat = _flatten_subcfg(sub_cfg)
        for strat in _strategy_specs(cfg, sub_name, quick):
            for s in cfg["seeds"]:
                specs.append({
                    "subscenario": sub_name,
                    "seed": int(s),
                    **flat,
                    **strat,
                })
    return specs


def run_one(cfg: dict, spec: dict) -> dict:
    seed = int(spec["seed"])
    duration = float(cfg["duration_s"])
    warmup = float(cfg.get("warmup_s", 0))
    n_devices = int(cfg.get("num_devices", 100))
    lam_global = float(cfg.get("lambda_global", 50))
    lam_per = lam_global / n_devices
    window = float(cfg.get("timestamp_window_s", 30))
    strategy = spec["strategy"]
    compromised_flag = bool(spec.get("compromised", True))
    method = str(spec.get("method", strategy))
    rep_cfg = cfg.get("reputation", {}) or {}

    env = simpy.Environment()
    ledger = make_ledger(cfg, seed)
    store = OffchainStore()
    collector = MetricsCollector(warmup_s=warmup)
    alerts: dict[str, list[tuple[float, float]]] = {}
    counts = {"malicious_accepted": 0, "malicious_attempted": 0}
    scheduled_manual: set[str] = set()

    def on_violation(device_id: str, t: float, reasons: list[str], severity: float) -> None:
        alerts.setdefault(device_id, []).append((float(t), float(severity)))
        if strategy == "manual" and device_id not in gateway.quarantined:
            if device_id in scheduled_manual:
                return
            w = float(spec.get("alert_window_s", 300.0))
            total = sum(s for ts, s in alerts[device_id] if t - ts <= w)
            if total >= float(spec.get("alert_threshold", 3.0)):
                scheduled_manual.add(device_id)
                env.process(manual_respond_proc(device_id, t))

    def manual_respond_proc(device_id: str, t_alert: float):
        miss_prob = float(spec.get("manual_miss_prob", 0.0))
        miss_rng = random.Random(derive_seed_int(seed, f"manual-miss:{device_id}"))
        if miss_rng.random() < miss_prob:
            return
        delay_rng = lognormal_rng(seed, f"manual-delay:{device_id}")
        from src.core.ledger import sample_lognormal_mean

        delay = sample_lognormal_mean(
            delay_rng,
            float(spec.get("manual_mean_delay_s", 300)),
            float(spec.get("manual_sigma", 0.5)),
        )
        yield env.timeout(delay)
        if env.now <= duration and device_id not in gateway.quarantined:
            gateway.revoke_device(device_id, env.now, reason=f"manual_{spec.get('manual_profile', 'normal')}")

    def periodic_proc():
        period = float(spec["periodic_s"])
        last_tick = 0.0
        threshold = float(spec.get("alert_threshold", 3.0))
        t = period
        while t <= duration + 1e-9:
            yield env.timeout(max(0.0, t - env.now))
            for dev in sorted(alerts):
                if dev in gateway.quarantined:
                    continue
                total = sum(s for ts, s in alerts[dev] if last_tick < ts <= env.now + 1e-12)
                if total >= threshold:
                    gateway.revoke_device(dev, env.now, reason="periodic")
            last_tick = env.now
            t += period

    def on_seal(anchor, records, receives, proof_sizes):
        collector.record_anchor(anchor, records, receives, proof_sizes)

    batch_cfg = cfg.get("gateway_batch", {}) or {}
    a_val = float(spec.get("alpha", NAN))
    t_val = float(spec.get("tau", NAN))
    severity_weights = cfg.get("severity_weights") or rep_cfg.get("severity_weights")
    overrides = {
        "timestamp_window_s": window,
        "anchor_median_s": float(cfg.get("anchor_latency", {}).get("median_s", 0.8)),
        "anchor_sigma": float(cfg.get("anchor_latency", {}).get("sigma", 0.5)),
        "reputation_enabled": (strategy == "reputation"),
        "alpha": a_val if not math.isnan(a_val) else 0.9,
        "tau": t_val if not math.isnan(t_val) else 0.7,
        "reputation_method": (
            str(spec.get("method", "ewma")) if strategy == "reputation" else "ewma"
        ),
        "sliding_window_size": int(spec.get("window_size", rep_cfg.get("sliding_window_size", 20))),
        "severity_weights": severity_weights,
        "adaptive_tau": bool(spec.get("adaptive_tau", rep_cfg.get("adaptive_tau", False))),
        "adaptive_tau_k": float(rep_cfg.get("adaptive_tau_k", 2.0)),
        "adaptive_tau_min": float(rep_cfg.get("adaptive_tau_min", 0.3)),
        "adaptive_tau_max": float(rep_cfg.get("adaptive_tau_max", 0.9)),
        "on_violation": on_violation,
        "on_seal": on_seal,
    }
    if (cfg.get("gateway") or {}).get("enabled") is False:
        cfg = {**cfg, "gateway": {k: v for k, v in (cfg.get("gateway") or {}).items() if k != "enabled"}}
    gateway = make_gateway(
        cfg, ledger, store, env, seed,
        batch_size=int(batch_cfg.get("batch_size", 50)),
        interval_s=float(batch_cfg.get("interval_s", 15)),
        overrides=overrides,
    )
    gateway.start()
    devices = make_devices(n_devices, seed, ledger)
    device_ids = [d.device_id for d in devices]
    if strategy == "reputation":
        for d in devices:
            gateway.reputation.setdefault(d.device_id, 1.0)
            gateway.reputation_history.setdefault(d.device_id, [(0.0, 1.0)])
    injector = AttackInjector(seed)

    # --- ground-truth compromise plan (paired across strategies) ---------
    plan: list[tuple[str, float]] = []
    if compromised_flag:
        count = spec.get("compromise_count")
        if count is None:
            frac = spec.get("compromise_fraction")
            if frac is not None and float(frac) > 0:
                count = max(1, int(round(float(frac) * n_devices)))
            else:
                count = 1
        count = int(count)
        lo, hi = cfg.get("compromise_time_range_s", [300, 900])
        # ensure enough time remains if range extends past duration
        hi = min(float(hi), max(float(lo), duration - 10.0))
        plan = injector.choose_compromised_plan(device_ids, count, float(lo), hi)
        for dev, tc in plan:
            injector.record_compromise(dev, tc)
    comp_times = {dev: tc for dev, tc in plan}
    compromised_ids = [dev for dev, _ in plan]

    # --- per-device benign anomaly probability ---------------------------
    benign_p: dict[str, float] = {}
    for d in devices:
        if spec["subscenario"] == "s2c" or str(cfg.get("benign_rate_mode", "")) == "mixed":
            r = random.Random(derive_seed_int(seed, f"benign-rate:{d.device_id}"))
            benign_p[d.device_id] = r.uniform(0.01, 0.05)
        else:
            benign_p[d.device_id] = float(spec.get("benign_violation_prob", 0.01))

    def make_cb(record, malicious: bool):
        dev_id = record.device_id

        def cb(rec, res, t_enq, t_start, t_finish):
            collector.record_accepted(t_finish) if res.accepted else None
            if malicious and res.accepted:
                counts["malicious_accepted"] += 1

        return cb

    def drop_cb(record, t_drop):
        collector.record_dropped(t_drop)

    def attack_active(device_id: str, now: float) -> bool:
        tc = comp_times.get(device_id)
        if tc is None or now < tc:
            return False
        on_s = float(spec.get("intermittent_on_s", 0.0) or 0.0)
        off_s = float(spec.get("intermittent_off_s", 0.0) or 0.0)
        if on_s > 0 or off_s > 0:
            period = max(on_s + off_s, 1e-9)
            if ((now - tc) % period) >= on_s:
                return False
        if bool(spec.get("coordinated", False)):
            if not in_coordinated_window(
                now,
                float(spec.get("coordination_period_s", 60.0)),
                float(spec.get("coordination_window_s", 10.0)),
            ):
                return False
        return True

    def effective_prob(now: float) -> float:
        p = float(spec.get("violation_prob", 0.0))
        ramp = float(spec.get("gradual_ramp_s", 0.0) or 0.0)
        if ramp > 0:
            start_p = float(spec.get("gradual_start_prob", 0.02))
            # ramp begins at the earliest compromise time of this simulation plan
            tc = min(comp_times.values()) if comp_times else now
            frac = min(1.0, max(0.0, (now - tc) / ramp))
            p = start_p + (p - start_p) * frac
        if bool(spec.get("coordinated", False)):
            p = max(p, float(spec.get("coordination_boost_prob", 0.0)))
        return min(1.0, max(0.0, p))

    def emit_malicious(record, now: float, vtype):
        injector.record_malicious(record.device_id, now, vtype)
        counts["malicious_attempted"] += 1
        collector.record_offered(now)
        yield from submit_record(
            env, gateway, record, make_cb(record, True), drop_cb
        )

    def submit_malicious(device, now: float, rng_p):
        vtype = injector.choose_violation(effective_prob(now))
        if vtype == "timestamp":
            off = (window + 5.0) if rng_p.random() < 0.5 else -(window + 5.0)
            rec = device.make_record(
                now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
                timestamp_offset=off,
            )
            yield from emit_malicious(rec, now, vtype)
        elif vtype == "counter_gap":
            rec = device.make_record(
                now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
                counter_delta=rng_p.choice([2, 3]),
            )
            yield from emit_malicious(rec, now, vtype)
        elif vtype == "policy":
            rec = device.make_record(now, payload=b"POLICY:out_of_range_value")
            yield from emit_malicious(rec, now, vtype)
        elif vtype == "burst":
            for _ in range(8):
                rec = device.make_record(
                    now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                )
                yield from emit_malicious(rec, now, vtype)
        else:
            rec = device.make_record(
                now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
            )
            yield from emit_malicious(rec, now, vtype)

    def submit_plain(device, now: float, rng_p, malicious_label=False):
        rec = device.make_record(
            now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
        )
        if malicious_label:
            injector.record_malicious(device.device_id, now, None)
            counts["malicious_attempted"] += 1
        collector.record_offered(now)
        yield from submit_record(env, gateway, rec, make_cb(rec, malicious_label), drop_cb)

    def submit_benign(device, now: float, rng_p, rng_a):
        p = benign_p[device.device_id]
        if rng_a.random() < p:
            kind = rng_a.choice(["skew", "duplicate", "burst", "loss"])
            if kind == "skew":
                off = (window + 5.0) if rng_p.random() < 0.5 else -(window + 5.0)
                rec = device.make_record(
                    now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1),
                    timestamp_offset=off,
                )
                collector.record_offered(now)
                yield from submit_record(env, gateway, rec, make_cb(rec, False), drop_cb)
            elif kind == "duplicate":
                rec = device.make_record(
                    now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                )
                collector.record_offered(now)
                yield from submit_record(env, gateway, rec, make_cb(rec, False), drop_cb)
                collector.record_offered(now)
                yield from submit_record(env, gateway, rec, make_cb(rec, False), drop_cb)
            elif kind == "burst":
                for _ in range(3):
                    rec = device.make_record(
                        now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                    )
                    collector.record_offered(now)
                    yield from submit_record(env, gateway, rec, make_cb(rec, False), drop_cb)
            else:  # loss: counter consumed, record never submitted -> next is a gap
                device.make_record(
                    now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                )
            return
        yield from submit_plain(device, now, rng_p)

    def device_proc(device):
        rng_t = traffic_rng(seed, device.device_id)
        rng_p = payload_rng(seed, device.device_id)
        rng_a = random.Random(derive_seed_int(seed, f"anomaly:{device.device_id}"))
        while True:
            mult = traffic_multiplier(cfg, env.now)
            yield env.timeout(rng_t.expovariate(lam_per * mult))
            if env.now >= duration:
                return
            tc = comp_times.get(device.device_id)
            if tc is not None and env.now >= tc and attack_active(device.device_id, env.now):
                yield from submit_malicious(device, env.now, rng_p)
            else:
                yield from submit_benign(device, env.now, rng_p, rng_a)

    for d in devices:
        env.process(device_proc(d))
    if strategy == "periodic" and compromised_flag or (strategy == "periodic"):
        env.process(periodic_proc())
    env.run(until=duration)
    gateway.flush(duration)

    # --- scoring against ground truth ------------------------------------
    # A device revoked before its compromise time was still benign: that is a
    # false positive, not a detection, and it has no damage window.
    pre_revoked = [
        d for d in compromised_ids
        if d in gateway.revoked_at and gateway.revoked_at[d] < comp_times[d]
    ]
    exposed_ids = [d for d in compromised_ids if d not in pre_revoked]
    revoked_comp = [d for d in exposed_ids if d in gateway.revoked_at]
    windows = [gateway.revoked_at[d] - comp_times[d] for d in revoked_comp]
    # NaN when every attack was pre-empted by a false positive (nothing to detect).
    if compromised_flag:
        detected = float(len(revoked_comp) > 0) if exposed_ids else NAN
    else:
        detected = 0.0
    damage_window = float(np.median(windows)) if windows else NAN
    t_revoke_primary = gateway.revoked_at.get(compromised_ids[0], NAN) if compromised_ids else NAN
    benign_ids = [d for d in device_ids if d not in comp_times]
    fp_devices = sum(1 for d in benign_ids if d in gateway.quarantined) + len(pre_revoked)
    n_fp_pool = len(benign_ids) + len(pre_revoked)
    n_comp = len(exposed_ids)
    fn_count = n_comp - len(revoked_comp)
    summary = collector.summary(duration)
    accepted = int(gateway.stats["accepted"])
    submitted = int(gateway.stats["submitted"])

    # reputation recovery after normal behaviour resumes (benign devices)
    benign_dips = 0
    recovery_times: list[float] = []
    if strategy == "reputation":
        for dev in benign_ids:
            hist = gateway.reputation_history.get(dev, [])
            if not hist:
                continue
            below = [i for i, (_, s) in enumerate(hist) if s < 0.95]
            if not below:
                continue
            benign_dips += 1
            last_below = below[-1]
            rec_after = [t for t, s in hist[last_below + 1:] if s >= 0.95]
            if rec_after and dev not in gateway.quarantined:
                recovery_times.append(rec_after[0] - hist[last_below][0])
    final_benign = [
        gateway.reputation[d] for d in benign_ids if d in gateway.reputation
    ]
    common = {
        "subscenario": spec["subscenario"],
        "strategy": strategy,
        "method": method,
        "manual_profile": spec.get("manual_profile", ""),
        "alpha": a_val,
        "tau": t_val,
        "periodic_s": float(spec.get("periodic_s", 0.0)),
        "window_size": spec.get("window_size", NAN),
        "tau_mode": spec.get("tau_mode", "fixed"),
        "adaptive_tau": int(bool(spec.get("adaptive_tau", rep_cfg.get("adaptive_tau", False)))),
        "alert_threshold": spec.get("alert_threshold", NAN),
        "alert_window_s": spec.get("alert_window_s", NAN),
        "manual_mean_delay_s": spec.get("manual_mean_delay_s", NAN),
        "manual_miss_prob": spec.get("manual_miss_prob", NAN),
        "seed": seed,
        "violation_prob": float(spec["violation_prob"]),
        "duration_s": duration,
        "compromise_fraction": spec.get("compromise_fraction") if spec.get("compromise_fraction") is not None else NAN,
        "n_devices": n_devices,
        "n_compromised_devices": len(compromised_ids),
        "n_exposed_devices": n_comp,
        "n_revoked_before_compromise": len(pre_revoked),
        "n_compromised_revoked": len(revoked_comp),
        "compromised_revocation_rate": (len(revoked_comp) / n_comp) if n_comp else NAN,
        "t_compromise_s": comp_times.get(compromised_ids[0], NAN) if compromised_ids else NAN,
        "t_revoke_s": float(t_revoke_primary),
        "damage_window_s": damage_window,
        "damage_window_median_s": damage_window,
        "damage_window_mean_s": float(np.mean(windows)) if windows else NAN,
        "damage_window_max_s": float(np.max(windows)) if windows else NAN,
        "detected": detected,
        "all_compromised_revoked": int(n_comp > 0 and len(revoked_comp) == n_comp),
        "malicious_accepted": int(counts["malicious_accepted"]),
        "malicious_attempted": int(counts["malicious_attempted"]),
        "malicious_accepted_rate": (
            counts["malicious_accepted"] / max(counts["malicious_attempted"], 1)
        ),
        "fp_devices": int(fp_devices),
        "fp_rate": fp_devices / max(n_fp_pool, 1),
        "fn_devices": int(fn_count),
        "fn_rate": (fn_count / n_comp) if n_comp else 0.0,
        "n_revoked_total": int(len(gateway.quarantined)),
        "n_benign_revoked": int(fp_devices),
        "n_accepted": accepted,
        "n_submitted": submitted,
        "n_offered": int(summary["n_offered"]),
        "n_dropped": int(summary["n_dropped"]),
        "accepted_ratio": accepted / max(submitted, 1),
        "throughput_rec_s": float(summary["throughput_rec_s"]),
        "offered_rate_rec_s": float(summary["offered_rate_rec_s"]),
        "queue_dropped": int(summary["n_dropped"]),
        "queue_overflows": int(gateway.stats["rejected_queue_full"]),
        "noise_alerts_total": sum(len(v) for v in alerts.values()),
        "benign_reputation_dips": int(benign_dips),
        "benign_recovery_time_mean_s": float(np.mean(recovery_times)) if recovery_times else NAN,
        "benign_recovery_time_p95_s": float(np.percentile(recovery_times, 95)) if recovery_times else NAN,
        "reputation_final_mean_benign": float(np.mean(final_benign)) if final_benign else NAN,
        "n_anchor_failures": int(summary["n_failed_anchors"]),
    }
    trace_devices = list(compromised_ids) + [d for d in benign_ids if d in gateway.quarantined]
    save_trace(
        cfg,
        f"s2_{spec['subscenario']}_{strategy}_{method}_a{a_val}_t{t_val}_p{spec.get('periodic_s', 0)}_m{spec.get('manual_profile', '')}_s{seed}",
        queue=gateway.queue_samples,
        throughput=throughput_series(collector.accepted_times),
        reputation=reputation_series(gateway.reputation_history, trace_devices),
    )
    return common
