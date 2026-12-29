"""Live simulation sessions for the UI: start/pause/resume/step/reset/speed,
timestamped event log, inspectable devices/batches/records, time-series.

Everything exposed to the frontend is produced by the backend simulation
(SimPy + TrustChain-IoT core models); the UI never invents outcomes.
"""
from __future__ import annotations

import copy
import math
import random
import threading
import time
import uuid
from typing import Any

import simpy

from backend.models import ScenarioConfig
from src.attacks.injector import AttackInjector
from src.core.auditor import Auditor
from src.core.device import derive_seed_int
from src.core.ledger import sample_lognormal_mean
from src.core.offchain import OffchainStore
from src.metrics.trace import reputation_series, throughput_series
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


def _payload_preview(payload: bytes, limit: int = 80) -> str:
    try:
        s = payload.decode("utf-8", errors="replace")
    except Exception:
        s = repr(payload)
    s = "".join(ch if ch.isprintable() else "." for ch in s)
    return s[:limit]


class LiveSession:
    def __init__(self, config: dict):
        model = ScenarioConfig.model_validate(config)
        self.cfg: dict[str, Any] = model.model_dump(exclude_none=True)
        self.session_id = uuid.uuid4().hex[:12]
        self.scenario = self.cfg["scenario"]
        self.seed = int(self.cfg.get("seed") if self.cfg.get("seed") is not None else (self.cfg.get("seeds") or [0])[0])
        self.duration = float(self.cfg.get("duration_s", 600.0))
        self.warmup = float(self.cfg.get("warmup_s", 0.0))
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.events: list[dict[str, Any]] = []
        self.event_seq = 0
        self.status = "created"
        self.paused = False
        self.step_budget = 0
        self.speed = 5.0  # simulated seconds per real second
        self.stop_flag = False
        self.thread: threading.Thread | None = None
        self._build()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        cfg = self.cfg
        scenario = self.scenario
        seed = self.seed
        self.env = simpy.Environment()
        self.ledger = make_ledger(cfg, seed)
        self.store = OffchainStore()
        self.auditor = Auditor(self.ledger, self.store)
        self.injector = AttackInjector(seed)
        self.events = []
        self.event_seq = 0
        self.stop_flag = False
        self.paused = False
        self.step_budget = 0
        self.status = "running"
        self.devices: dict[str, dict[str, Any]] = {}
        self.batches: dict[int, dict[str, Any]] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.record_order: list[str] = []
        self.anchors_by_seq: dict[int, Any] = {}
        self.queue_series: list[list[float]] = [[0.0, 0.0]]
        self.accepted_times: list[float] = []
        self.rep_series: dict[str, list[tuple[float, float]]] = {}
        self.detected_batches: set[int] = set()
        self.tamper_at: float | None = None
        self.tampered_leaves: set[str] = set()
        self.alerts: dict[str, list[tuple[float, float]]] = {}
        self.scheduled_manual: set[str] = set()
        self.stats: dict[str, Any] = {
            "offered": 0, "accepted": 0, "rejected": 0, "dropped": 0,
            "violations": 0, "anchored_batches": 0, "anchored_records": 0,
            "tampered_records": 0, "detections": 0, "revoked_devices": 0,
            "pending_records": 0, "queue_overflows": 0,
        }
        self.started_at_wall = time.time()
        self._setup_simulation()

    def _emit(self, kind: str, t: float | None = None, **data: Any) -> None:
        ev = {
            "index": self.event_seq,
            "time": float(self.env.now if t is None else t),
            "type": kind,
            "data": data,
        }
        with self.cond:
            self.events.append(ev)
            self.event_seq += 1
            self.cond.notify_all()

    def _new_record(self, record, malicious: bool = False) -> dict[str, Any]:
        leaf = record.leaf.hex()
        rec = {
            "leaf": leaf,
            "leaf_short": leaf[:12],
            "device_id": record.device_id,
            "counter": int(record.counter),
            "timestamp": float(record.timestamp),
            "payload": _payload_preview(record.payload),
            "status": "Pending",
            "reason": "",
            "violation": False,
            "malicious": bool(malicious),
            "batch_seq": None,
            "source_revoked": False,
            "created_at": float(self.env.now),
        }
        self.records[leaf] = rec
        self.record_order.append(leaf)
        dev = self.devices.get(record.device_id)
        if dev is not None:
            dev["records_emitted"] += 1
        self._emit("record_generated", record=leaf, device_id=record.device_id,
                   counter=rec["counter"], malicious=bool(malicious))
        return rec

    def _record(self, record) -> dict[str, Any] | None:
        key = getattr(record, "leaf", record)
        if isinstance(key, (bytes, bytearray)):
            key = key.hex()
        rec = self.records.get(key)
        if rec is None and isinstance(key, str) and len(key) > 12:
            # fall back to short leaf
            for k, v in self.records.items():
                if k.startswith(key):
                    return v
        return rec

    def _public_batch(self, b: dict[str, Any]) -> dict[str, Any]:
        return dict(b)

    def _setup_simulation(self) -> None:
        cfg = self.cfg
        scenario = self.scenario
        seed = self.seed
        n_devices = int(cfg.get("num_devices", 100))
        gw_cfg = cfg.get("gateway") or {}
        batch_cfg = cfg.get("gateway_batch") or {}
        audit_cfg = cfg.get("audit") or {}
        rep_cfg = cfg.get("reputation") or {}
        fairness = cfg.get("fairness") or {}

        # --- scenario-specific selectors ---
        if scenario == "s1":
            batch_size = int(cfg.get("batch_size") or (cfg.get("batch_sizes") or [10])[0])
            interval_s = float(cfg.get("interval_s") or (cfg.get("intervals_s") or [5])[0])
            lambda_global = float(cfg.get("lambda_global") or (cfg.get("lambda_levels") or [50])[0])
            self.strategy = "s1"
            self.policy = None
            gateway_overrides = {"enable_anchoring": True}
        elif scenario == "s2":
            batch_size = int(cfg.get("batch_size") or batch_cfg.get("batch_size", 50))
            interval_s = float(cfg.get("interval_s") or batch_cfg.get("interval_s", 15))
            lambda_global = float(cfg.get("lambda_global", 50))
            self.strategy = str(cfg.get("strategy") or "reputation")
            self.policy = None
            gateway_overrides = {}
        else:
            batch_size = int(cfg.get("batch_size") or batch_cfg.get("batch_size", 50))
            interval_s = float(cfg.get("interval_s") or batch_cfg.get("interval_s", 15))
            lambda_global = float(cfg.get("lambda_global", 50))
            self.strategy = "s3"
            self.policy = str(cfg.get("policy") or (cfg.get("policies") or ["anchor_all"])[0])
            gateway_overrides = {"revocation_policy": self.policy}

        self.batch_size = batch_size
        self.interval_s = interval_s
        self.lambda_global = lambda_global
        self.lambda_per = lambda_global / max(n_devices, 1)
        self.n_devices = n_devices

        if scenario == "s1":
            rep_enabled = False
            alpha = float(rep_cfg.get("alpha") or 0.9)
            tau = float(rep_cfg.get("tau") or 0.7)
            method = "ewma"
        elif scenario == "s2":
            rep_enabled = self.strategy == "reputation"
            method = str(cfg.get("method") or rep_cfg.get("method") or (rep_cfg.get("methods") or ["ewma"])[0])
            if method not in ("ewma", "sliding_window"):
                method = "ewma"
            alpha = float(cfg.get("alpha") or rep_cfg.get("alpha") or (rep_cfg.get("alphas") or [0.9])[0])
            tau = float(cfg.get("tau") or rep_cfg.get("tau") or (rep_cfg.get("taus") or [0.7])[0])
        else:
            rep_enabled = True
            method = str(cfg.get("method") or rep_cfg.get("method") or "ewma")
            if method not in ("ewma", "sliding_window"):
                method = "ewma"
            alpha = float(cfg.get("alpha") or rep_cfg.get("alpha") or 0.9)
            tau = float(cfg.get("tau") or rep_cfg.get("tau") or 0.6)
        self.rep_enabled = rep_enabled
        self.rep_method = method

        gateway_overrides.update({
            "enable_anchoring": True,
            "batch_size": batch_size,
            "interval_s": interval_s,
            "anchor_median_s": float((cfg.get("anchor_latency") or {}).get("median_s", 0.8)),
            "anchor_sigma": float((cfg.get("anchor_latency") or {}).get("sigma", 0.5)),
            "reputation_enabled": rep_enabled,
            "alpha": alpha,
            "tau": tau,
            "reputation_method": method,
            "sliding_window_size": int(rep_cfg.get("sliding_window_size", 20)),
            "severity_weights": rep_cfg.get("severity_weights"),
            "adaptive_tau": bool(rep_cfg.get("adaptive_tau", False)),
            "adaptive_tau_k": float(rep_cfg.get("adaptive_tau_k", 2.0)),
            "adaptive_tau_min": float(rep_cfg.get("adaptive_tau_min", 0.3)),
            "adaptive_tau_max": float(rep_cfg.get("adaptive_tau_max", 0.9)),
            "on_seal": self._on_seal_cb,
            "on_revoke": self._on_revoke_cb,
            "on_event": self._on_gateway_event,
            "on_violation": self._on_violation_cb,
            "on_pending_decision": self._on_pending_decision_cb,
            "on_reputation": self._on_reputation_cb,
        })
        self.gateway = make_gateway(
            cfg, self.ledger, self.store, self.env, seed,
            batch_size=batch_size, interval_s=interval_s, overrides=gateway_overrides,
        )
        self.gateway.start()
        self.device_objs = make_devices(n_devices, seed, self.ledger)
        for d in self.device_objs:
            self.devices[d.device_id] = {
                "device_id": d.device_id,
                "status": "active",
                "reputation": 1.0,
                "revoked_at": None,
                "revocation_reason": None,
                "compromised_at": None,
                "records_emitted": 0,
                "records_accepted": 0,
                "records_rejected": 0,
            }
            self.rep_series[d.device_id] = [(0.0, 1.0)]
            if rep_enabled:
                self.gateway.reputation.setdefault(d.device_id, 1.0)
                self.gateway.reputation_history.setdefault(d.device_id, [(0.0, 1.0)])

        # --- schedules: end, attacks, audits ---
        self.env.process(self._end_proc())
        if scenario == "s1":
            self._setup_tampering()
            self._setup_audit_processes()
        else:
            self._setup_compromise_plan()
            self._setup_live_strategy_processes()
        self._setup_audit_processes(final_only=True)
        for d in self.device_objs:
            self.env.process(self._device_proc(d))

    # ------------------------------------------------------ gateway callbacks
    def _on_seal_cb(self, anchor, records, receives, proof_sizes):
        pass  # state/batches handled in _on_gateway_event("batch_sealed")

    def _on_gateway_event(self, kind: str, payload: dict[str, Any]) -> None:
        now = float(self.env.now)
        if kind == "record_enqueued":
            rec = self._record(payload.get("record"))
            if rec:
                rec["status"] = "Pending"
                rec["queued_at"] = now
            qlen = int(payload.get("queue_len", 0))
            self.queue_series.append([now, float(qlen)])
            self._emit("record_enqueued", record=rec["leaf"] if rec else None,
                       device_id=rec["device_id"] if rec else None, queue_len=qlen)
        elif kind == "record_dequeued":
            rec = self._record(payload.get("record"))
            qlen = int(payload.get("queue_len", 0))
            self.queue_series.append([now, float(qlen)])
            self._emit("record_dequeued", record=rec["leaf"] if rec else None,
                       wait_s=float(payload.get("wait_s", 0.0)), queue_len=qlen)
        elif kind == "record_dropped":
            rec = self._record(payload.get("record"))
            self.stats["queue_overflows"] = self.stats.get("queue_overflows", 0) + 1
            self._emit("queue_overflow", record=rec["leaf"] if rec else None,
                       device_id=rec["device_id"] if rec else None,
                       reason=payload.get("reason", "queue_full"), t=payload.get("t", now))
        elif kind == "record_processed":
            rec = self._record(payload.get("record"))
            res = payload.get("result")
            if rec is not None:
                rec["service_wait_s"] = round(float(payload.get("wait_s", 0.0)), 6)
                rec["service_s"] = round(float(payload.get("service_s", 0.0)), 6)
            self._emit("record_processed", record=rec["leaf"] if rec else None,
                       accepted=bool(res.accepted) if res else False,
                       reason=res.reason if res else "",
                       wait_s=float(payload.get("wait_s", 0.0)),
                       service_s=float(payload.get("service_s", 0.0)))
        elif kind == "record_accepted":
            rec = self._record(payload.get("record"))
            if rec is not None:
                rec["status"] = "Accepted"
                rec["reason"] = payload.get("reason", "accepted")
                rec["violation"] = bool(payload.get("violation", False))
                rec["accepted_at"] = now
                dev = self.devices.get(rec["device_id"])
                if dev:
                    dev["records_accepted"] += 1
            self.stats["accepted"] += 1
            if payload.get("violation"):
                self.stats["violations"] += 1
            self.accepted_times.append(now)
            self._emit("record_accepted", record=rec["leaf"] if rec else None,
                       device_id=rec["device_id"] if rec else None,
                       reason=payload.get("reason", "accepted"),
                       violation=bool(payload.get("violation", False)),
                       reputation=payload.get("reputation"))
        elif kind == "record_rejected":
            rec = self._record(payload.get("record"))
            if rec is not None:
                rec["status"] = "Rejected"
                rec["reason"] = payload.get("reason", "rejected")
                dev = self.devices.get(rec["device_id"])
                if dev:
                    dev["records_rejected"] += 1
            self.stats["rejected"] += 1
            self._emit("record_rejected", record=rec["leaf"] if rec else None,
                       device_id=rec["device_id"] if rec else None,
                       reason=payload.get("reason", "rejected"))
        elif kind == "batch_sealed":
            anchor = payload["anchor"]
            records = payload["records"]
            self._register_batch(anchor, records, payload.get("proof_sizes") or [])
        elif kind == "device_revoked":
            pass  # handled in on_revoke callback
        elif kind == "revocation_policy_applied":
            self._emit("revocation_policy_applied", policy=payload.get("policy"),
                       device_id=payload.get("device_id"),
                       rejected=payload.get("rejected", 0), **{
                           k: v for k, v in payload.items()
                           if k not in ("policy", "device_id", "rejected")
                       })

    def _register_batch(self, anchor, records, proof_sizes) -> None:
        now = float(self.env.now)
        seq = int(anchor.seq)
        leaves = [r.leaf.hex() for r in records]
        batch = {
            "seq": seq,
            "size": len(records),
            "root": anchor.root.hex(),
            "root_short": anchor.root.hex()[:16],
            "sealed_at": float(anchor.sealed_at),
            "committed_at": float(anchor.committed_at) if anchor.committed else None,
            "committed": bool(anchor.committed),
            "attempts": int(getattr(anchor, "attempts", 1)),
            "failed_attempts": int(getattr(anchor, "failed_attempts", 0)),
            "status": "Pending" if anchor.committed else "Failed",
            "leaves": leaves,
            "proof_bytes": [int(p) for p in proof_sizes],
            "flagged_sources": list(getattr(anchor, "flagged_sources", ())),
            "detected_at": None,
        }
        self.batches[seq] = batch
        self.anchors_by_seq[seq] = anchor
        for leaf in leaves:
            rec = self.records.get(leaf)
            if rec:
                rec["batch_seq"] = seq
                rec["status"] = "Accepted"
                if rec["device_id"] in batch["flagged_sources"]:
                    rec["source_revoked"] = True
        self._emit(
            "batch_sealed", batch_seq=seq, size=len(records), root=batch["root"],
            root_short=batch["root_short"], n_records=len(records),
            attempts=batch["attempts"], committed=bool(anchor.committed),
            flagged_sources=batch["flagged_sources"],
        )
        if anchor.committed and anchor.committed_at is not None:
            self.env.process(self._commit_proc(anchor))

    def _commit_proc(self, anchor):
        delay = max(0.0, float(anchor.committed_at) - self.env.now)
        if delay > 0:
            yield self.env.timeout(delay)
        now = float(self.env.now)
        batch = self.batches.get(int(anchor.seq))
        if batch is not None:
            batch["status"] = "Anchored"
            batch["anchored_at"] = now
            for leaf in batch["leaves"]:
                rec = self.records.get(leaf)
                if rec and rec["status"] == "Accepted":
                    rec["status"] = "Anchored"
                    rec["anchored_at"] = now
        self.stats["anchored_batches"] += 1
        self.stats["anchored_records"] += int(anchor.n_records)
        self._emit("anchor_committed", batch_seq=int(anchor.seq),
                   committed_at=now, commit_latency_s=now - float(anchor.sealed_at),
                   root=anchor.root.hex())
        # verify-after-commit auditing for S1
        if self.scenario == "s1":
            strat = str((self.cfg.get("audit") or {}).get("strategy", "hybrid"))
            if strat in ("hybrid", "verify_after_commit"):
                self._run_audit([anchor], sampling=False, trigger="verify_after_commit")

    def _on_revoke_cb(self, device_id: str, t: float, reason: str) -> None:
        dev = self.devices.get(device_id)
        if dev is not None:
            dev["status"] = "Revoked"
            dev["revoked_at"] = float(t)
            dev["revocation_reason"] = reason
        self.stats["revoked_devices"] = sum(
            1 for d in self.devices.values() if d["status"] == "Revoked"
        )
        self._emit("device_revoked", device_id=device_id, reason=reason,
                   t=float(t), reputation=dev["reputation"] if dev else None)

    def _on_pending_decision_cb(self, device_id: str, records, decision: str, t: float) -> None:
        leaves = []
        for r in records:
            rec = self._record(r)
            if rec:
                rec["status"] = "Rejected"
                rec["reason"] = "rejected_pending_policy"
                leaves.append(rec["leaf"])
        self.stats["pending_records"] = len(self.gateway.pending) if hasattr(self, "gateway") else 0
        self._emit("pending_records_rejected", device_id=device_id,
                   count=len(records), leaves=leaves, t=float(t))

    def _on_reputation_cb(self, device_id: str, t: float, score: float, violation: bool) -> None:
        dev = self.devices.get(device_id)
        if dev is not None:
            dev["reputation"] = float(score)
        self.rep_series.setdefault(device_id, []).append((float(t), float(score)))
        self._emit("reputation_update", device_id=device_id, reputation=float(score),
                   violation=bool(violation), t=float(t))

    def _on_violation_cb(self, device_id: str, t: float, reasons: list[str], severity: float) -> None:
        self.alerts.setdefault(device_id, []).append((float(t), float(severity)))
        if self.scenario == "s2" and self.strategy == "manual" and device_id not in self.gateway.quarantined:
            if device_id in self.scheduled_manual:
                return
            fairness = self.cfg.get("fairness") or {}
            w = float(fairness.get("alert_window_s", 300.0))
            total = sum(s for ts, s in self.alerts[device_id] if t - ts <= w)
            if total >= float(fairness.get("alert_threshold", 3.0)):
                self.scheduled_manual.add(device_id)
                self.env.process(self._manual_respond_proc(device_id))

    # -------------------------------------------------------- S2/S3 attack ----
    def _setup_compromise_plan(self) -> None:
        cfg = self.cfg
        seed = self.seed
        attack = cfg.get("attack") or {}
        sub = {}
        if self.scenario == "s2":
            subs = cfg.get("subscenarios") or {}
            chosen = None
            if cfg.get("subscenario") in subs:
                chosen = cfg["subscenario"]
            elif subs:
                chosen = next(iter(subs))
            sub = subs.get(chosen, {}) if chosen else {}
        self.subscenario = sub

        if self.scenario == "s2":
            compromised_flag = bool(sub.get("compromised", True))
            count = sub.get("compromise_count")
            if count is None:
                frac = sub.get("compromise_fraction")
                count = max(1, int(round(float(frac) * self.n_devices))) if frac else (1 if compromised_flag else 0)
            count = int(count) if compromised_flag else 0
            self.comp_violation_prob = float(sub.get("violation_prob", 0.15))
            self.benign_p = float(sub.get("benign_violation_prob", 0.01))
            intermittent = sub.get("intermittent") or {}
            gradual = sub.get("gradual") or {}
            coord = sub.get("coordinated") if isinstance(sub.get("coordinated"), dict) else {}
            self.attack_coordinated = bool(sub.get("coordinated"))
            self.interm_on = float(intermittent.get("on_s", 0.0))
            self.interm_off = float(intermittent.get("off_s", 0.0))
            self.gradual_ramp = float(gradual.get("ramp_s", 0.0))
            self.gradual_start = float(gradual.get("start_prob", 0.02))
            self.coord_period = float(coord.get("period_s", 60.0))
            self.coord_window = float(coord.get("window_s", 10.0))
            self.coord_boost = float(coord.get("boost_prob", 0.0))
        else:
            frac = float(attack.get("compromise_fraction", 0.02))
            count = attack.get("compromise_count")
            count = int(count) if count is not None else (max(1, int(round(frac * self.n_devices))) if frac > 0 else 0)
            self.comp_violation_prob = float(attack.get("violation_prob", 0.25))
            self.benign_p = float(cfg.get("benign_violation_prob", 0.01))
            self.interm_on = float(attack.get("intermittent_on_s", 0.0))
            self.interm_off = float(attack.get("intermittent_off_s", 0.0))
            self.gradual_ramp = 0.0
            self.gradual_start = 0.02
            self.attack_coordinated = bool(attack.get("coordinated", False))
            self.coord_period = float(attack.get("coordination_period_s", 60.0))
            self.coord_window = float(attack.get("coordination_window_s", 10.0))
            self.coord_boost = 0.0

        lo, hi = cfg.get("compromise_time_range_s", [0.2 * self.duration, 0.5 * self.duration])
        hi = min(float(hi), max(float(lo), self.duration - 5.0))
        plan = self.injector.choose_compromised_plan(
            [d.device_id for d in self.device_objs], count, float(lo), hi
        )
        self.comp_times = {dev: tc for dev, tc in plan}
        self.compromised_ids = [dev for dev, _ in plan]
        for dev, tc in plan:
            self.injector.record_compromise(dev, tc)
            self.devices[dev]["compromised_at"] = float(tc)
            self.env.process(self._compromise_event_proc(dev, tc))

    def _compromise_event_proc(self, device_id: str, tc: float):
        delay = max(0.0, float(tc) - self.env.now)
        if delay > 0:
            yield self.env.timeout(delay)
        self._emit("device_compromised", device_id=device_id, t=float(self.env.now))

    def _attack_active(self, device_id: str, now: float) -> bool:
        tc = self.comp_times.get(device_id)
        if tc is None or now < tc:
            return False
        if self.interm_on > 0 or self.interm_off > 0:
            period = max(self.interm_on + self.interm_off, 1e-9)
            if ((now - tc) % period) >= self.interm_on:
                return False
        if getattr(self, "attack_coordinated", False):
            if not in_coordinated_window(now, self.coord_period, self.coord_window):
                return False
        return True

    def _effective_prob(self, device_id: str, now: float) -> float:
        p = float(self.comp_violation_prob)
        if self.gradual_ramp > 0:
            tc = self.comp_times.get(device_id, now)
            frac = min(1.0, max(0.0, (now - tc) / self.gradual_ramp))
            p = self.gradual_start + (p - self.gradual_start) * frac
        if getattr(self, "attack_coordinated", False):
            p = max(p, self.coord_boost)
        return min(1.0, max(0.0, p))

    def _setup_live_strategy_processes(self) -> None:
        if self.scenario == "s2" and self.strategy == "periodic":
            self.env.process(self._periodic_tick_proc())
        if self.scenario == "s2" and self.strategy == "manual":
            pass  # manual responses scheduled from violations

    def _manual_respond_proc(self, device_id: str):
        cfg = self.cfg
        manual = cfg.get("manual") or {}
        profiles = manual.get("profiles") or {}
        profile_name = str(cfg.get("manual_profile") or "normal")
        prof = profiles.get(profile_name, manual)
        miss_prob = float(prof.get("miss_prob", manual.get("miss_prob", 0.0)))
        miss_rng = random.Random(derive_seed_int(self.seed, f"manual-miss:{device_id}"))
        self._emit("manual_alert", device_id=device_id, profile=profile_name)
        if miss_rng.random() < miss_prob:
            self._emit("manual_response_missed", device_id=device_id)
            return
        delay_rng = lognormal_rng(self.seed, f"manual-delay:{device_id}")
        delay = sample_lognormal_mean(
            delay_rng,
            float(prof.get("mean_delay_s", manual.get("mean_delay_s", 300.0))),
            float(prof.get("sigma", manual.get("sigma", 0.5))),
        )
        yield self.env.timeout(delay)
        if self.env.now <= self.duration and device_id not in self.gateway.quarantined:
            self.gateway.revoke_device(device_id, self.env.now, reason=f"manual_{profile_name}")

    def _periodic_tick_proc(self):
        period = float(self.cfg.get("periodic_interval_s") or (self.cfg.get("periodic_s") or [60.0])[0])
        fairness = self.cfg.get("fairness") or {}
        threshold = float(fairness.get("alert_threshold", 3.0))
        last_tick = 0.0
        t = period
        while t <= self.duration + 1e-9:
            yield self.env.timeout(max(0.0, t - self.env.now))
            for dev in sorted(self.alerts):
                if dev in self.gateway.quarantined:
                    continue
                total = sum(s for ts, s in self.alerts[dev] if last_tick < ts <= self.env.now + 1e-9)
                if total >= threshold:
                    self.gateway.revoke_device(dev, self.env.now, reason="periodic")
            last_tick = self.env.now
            t += period

    # ----------------------------------------------------------- S1 tamper ---
    def _setup_tampering(self) -> None:
        tamper_cfg = self.cfg.get("tamper") or {}
        self.tamper_scenario = str(tamper_cfg.get("scenario", "pre_anchoring"))
        self.tamper_fields = list(tamper_cfg.get("fields", ["payload"]))
        self.tamper_n_records = int(tamper_cfg.get("n_records", 3))
        self.tamper_n_events = int(tamper_cfg.get("n_events", 3))
        self.tamper_rng = random.Random(derive_seed_int(self.seed, "live-tamper-targets"))
        frac = self.cfg.get("tamper_time_range_fraction", [0.3, 0.7])
        if self.tamper_scenario == "repeated":
            times = self.injector.choose_tamper_times(
                self.duration, float(frac[0]), float(frac[1]), self.tamper_n_events
            )
        else:
            times = [self.injector.choose_tamper_time(self.duration, float(frac[0]), float(frac[1]))]
        self.env.process(self._tamper_proc(times))

    def _tamper_proc(self, times: list[float]):
        for t_time in times:
            delay = max(0.0, float(t_time) - self.env.now)
            if delay > 0:
                yield self.env.timeout(delay)
            if self.env.now >= self.duration:
                return
            self._inject_tamper()

    def _inject_tamper(self) -> None:
        now = float(self.env.now)
        leaves = self.store.leaves_in_order
        if not leaves:
            return
        anchored = []
        for a in self.ledger.anchors_committed_at(now):
            anchored.extend(a.leaf_keys)
        pending_leaves = [r.leaf for r in self.gateway.pending]
        strategy = self.tamper_scenario
        targets: list[bytes] = []
        field = self.tamper_fields[0]
        if strategy == "pre_anchoring":
            targets = [leaves[-1]]
        elif strategy == "historical":
            pool = anchored if anchored else leaves
            targets = [self.tamper_rng.choice(pool)]
            field = self.tamper_rng.choice(self.tamper_fields)
        elif strategy == "multiple":
            pool = list(leaves)
            k = min(len(pool), max(1, self.tamper_n_records))
            targets = self.tamper_rng.sample(pool, k)
        elif strategy == "selective":
            pool = pending_leaves if pending_leaves else leaves
            targets = [pool[-1] if self.tamper_rng.random() < 0.5 else self.tamper_rng.choice(pool)]
            field = self.tamper_rng.choice(self.tamper_fields)
        elif strategy == "repeated":
            fresh = [k for k in leaves if k.hex() not in self.tampered_leaves]
            targets = [self.tamper_rng.choice(fresh)] if fresh else [leaves[-1]]
            field = self.tamper_rng.choice(self.tamper_fields)
        for leaf in targets:
            ev = self.injector.tamper_leaf(self.store, leaf, now, field=field)
            if ev is None:
                continue
            if self.tamper_at is None:
                self.tamper_at = now
            key = leaf.hex()
            self.tampered_leaves.add(key)
            self.stats["tampered_records"] = len(self.tampered_leaves)
            rec = self.records.get(key)
            if rec is not None:
                rec["status"] = "Tampered"
                rec["tampered_at"] = now
                rec["tamper_field"] = field
                batch = self.batches.get(rec.get("batch_seq")) if rec.get("batch_seq") is not None else None
                if batch is not None and batch["status"] == "Anchored":
                    batch["status"] = "Tampered"
            self._emit("tamper_injected", record=key, leaf_short=key[:12],
                       device_id=ev.device_id, field=field,
                       detail=ev.detail, scenario=strategy)

    # ------------------------------------------------------------ auditing ---
    def _setup_audit_processes(self, final_only: bool = False) -> None:
        cfg = self.cfg
        if final_only:
            if self.scenario in ("s2", "s3"):
                period = float((cfg.get("audit") or {}).get("period_s", 30.0) or 30.0)
                if period > 0:
                    self.env.process(self._periodic_audit_proc(period, "periodic_full"))
            return
        audit_cfg = cfg.get("audit") or {}
        strat = str(audit_cfg.get("strategy", "hybrid"))
        period = float(audit_cfg.get("period_s", cfg.get("audit_period_s", 10.0)) or 10.0)
        if strat in ("hybrid", "periodic_full"):
            self.env.process(self._periodic_audit_proc(period, "periodic_full"))
        elif strat == "random_sampling":
            self.env.process(self._periodic_audit_proc(period, "random_sampling"))
        elif strat == "on_demand":
            times = audit_cfg.get("on_demand_times_s") or [0.8 * self.duration]
            self.env.process(self._on_demand_audit_proc(times))

    def _periodic_audit_proc(self, period: float, kind: str):
        while self.env.now + period <= self.duration + 1e-9:
            yield self.env.timeout(period)
            anchors = self.ledger.anchors_committed_at(self.env.now)
            if not anchors:
                continue
            self._run_audit(anchors, sampling=(kind == "random_sampling"), trigger=kind)

    def _on_demand_audit_proc(self, times):
        for t_req in sorted(float(x) for x in times):
            if t_req > self.duration:
                return
            delay = max(0.0, t_req - self.env.now)
            if delay > 0:
                yield self.env.timeout(delay)
            anchors = self.ledger.anchors_committed_at(self.env.now)
            if anchors:
                self._run_audit(anchors, sampling=False, trigger="on_demand")

    def _run_audit(self, anchors, sampling: bool, trigger: str) -> None:
        if not anchors:
            return
        if sampling:
            frac = float((self.cfg.get("audit") or {}).get("sample_fraction", 0.1))
            rng = getattr(self, "_sample_rng", None)
            if rng is None:
                rng = lognormal_rng(self.seed, "live-audit-sampling")
                self._sample_rng = rng
            out = self.auditor.audit_sampling(anchors, rng, frac)
        else:
            out = self.auditor.audit_full(anchors)
        now = float(self.env.now)
        self._emit("audit_completed", trigger=trigger, detected=bool(out.detected),
                   batches_checked=int(out.checked), records_checked=int(out.records_checked),
                   proofs_checked=int(out.proofs_checked),
                   batches=out.detected_batches, cpu_ms=round(out.cpu_s * 1000.0, 4))
        if not out.detected:
            return
        for seq in out.detected_batches:
            anchor = self.anchors_by_seq.get(seq)
            batch = self.batches.get(seq)
            if batch is not None:
                batch["status"] = "Detected"
                batch["detected_at"] = now
            if anchor is not None:
                for key in anchor.leaf_keys:
                    recomputed = self.store.recomputed_leaf(key)
                    if recomputed != key:
                        rec = self.records.get(key.hex())
                        if rec is not None:
                            rec["status"] = "Detected"
                            rec["detected_at"] = now
            if seq not in self.detected_batches:
                self.detected_batches.add(seq)
                self.stats["detections"] += 1
                delay = (now - self.tamper_at) if self.tamper_at is not None else None
                self._emit("tamper_detected", batch_seq=int(seq), detected_at=now,
                           detection_delay_s=delay, trigger=trigger)

    # ------------------------------------------------------------- devices ---
    def _device_proc(self, device):
        seed = self.seed
        rng_t = traffic_rng(seed, device.device_id)
        rng_p = payload_rng(seed, device.device_id)
        rng_a = random.Random(derive_seed_int(seed, f"anomaly:{device.device_id}"))
        window = float(self.cfg.get("timestamp_window_s", 30.0))
        while True:
            mult = traffic_multiplier(self.cfg, self.env.now)
            yield self.env.timeout(rng_t.expovariate(max(self.lambda_per * mult, 1e-9)))
            if self.env.now >= self.duration:
                return
            now = float(self.env.now)
            if self.scenario == "s1":
                rec = device.make_record(
                    now, payload=sensor_payload(rng_p, device.device_id, device.counter + 1)
                )
                self._new_record(rec, malicious=False)
                self.stats["offered"] += 1
                yield from submit_record(
                    self.env, self.gateway, rec,
                    self._live_on_result, self._live_on_drop,
                )
            else:
                compromised = device.device_id in self.comp_times and now >= self.comp_times[device.device_id]
                if compromised and self._attack_active(device.device_id, now):
                    yield from self._emit_malicious(device, now, rng_p, window)
                else:
                    yield from self._emit_benign(device, now, rng_p, rng_a, window)

    def _live_on_result(self, record, res, t_enq, t_start, t_finish):
        pass  # gateway events already update record state

    def _live_on_drop(self, record, t_drop):
        rec = self._record(record)
        if rec is not None and rec["status"] not in ("Accepted", "Anchored"):
            rec["status"] = "Rejected"
            rec["reason"] = "dropped_queue_full"
        self.stats["dropped"] += 1
        self._emit("record_dropped", record=rec["leaf"] if rec else None,
                   device_id=rec["device_id"] if rec else None,
                   reason="retries_exhausted")

    def _emit_record(self, device, record, now: float, malicious: bool, vtype, window: float):
        self._new_record(record, malicious=malicious)
        if malicious:
            self.injector.record_malicious(device.device_id, now, vtype)
            self._emit("malicious_record_emitted", record=record.leaf.hex(),
                       device_id=device.device_id, violation_type=vtype or "none")
        self.stats["offered"] += 1
        yield from submit_record(
            self.env, self.gateway, record, self._live_on_result, self._live_on_drop,
        )

    def _emit_malicious(self, device, now: float, rng_p, window: float):
        if self.scenario == "s2":
            p = self._effective_prob(device.device_id, now)
        else:
            p = float(self.comp_violation_prob)
        vtype = self.injector.choose_violation(p)
        pfx = device.device_id
        c = device.counter + 1
        if vtype == "timestamp":
            off = (window + 5.0) if rng_p.random() < 0.5 else -(window + 5.0)
            rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c), timestamp_offset=off)
            yield from self._emit_record(device, rec, now, True, vtype, window)
        elif vtype == "counter_gap":
            rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c),
                                     counter_delta=rng_p.choice([2, 3]))
            yield from self._emit_record(device, rec, now, True, vtype, window)
        elif vtype == "policy":
            rec = device.make_record(now, payload=b"POLICY:out_of_range_value")
            yield from self._emit_record(device, rec, now, True, vtype, window)
        elif vtype == "burst":
            for _ in range(8):
                rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c))
                yield from self._emit_record(device, rec, now, True, vtype, window)
        else:
            rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c))
            yield from self._emit_record(device, rec, now, True, vtype, window)

    def _emit_benign(self, device, now: float, rng_p, rng_a, window: float):
        pfx = device.device_id
        c = device.counter + 1
        if rng_a.random() < self.benign_p:
            kind = rng_a.choice(["skew", "duplicate", "burst", "loss"])
            if kind == "skew":
                off = (window + 5.0) if rng_p.random() < 0.5 else -(window + 5.0)
                rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c), timestamp_offset=off)
                yield from self._emit_record(device, rec, now, False, None, window)
            elif kind == "duplicate":
                rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c))
                yield from self._emit_record(device, rec, now, False, None, window)
                yield from self._emit_record(device, rec, now, False, None, window)
            elif kind == "burst":
                for _ in range(3):
                    rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c))
                    yield from self._emit_record(device, rec, now, False, None, window)
            else:
                device.make_record(now, payload=sensor_payload(rng_p, pfx, c))
            return
        rec = device.make_record(now, payload=sensor_payload(rng_p, pfx, c))
        yield from self._emit_record(device, rec, now, False, None, window)

    def _end_proc(self):
        yield self.env.timeout(self.duration)
        anchors = self.ledger.anchors_committed_at(self.env.now)
        if self.scenario in ("s2", "s3") and anchors:
            # final integrity verification of anchored records
            self._run_audit(anchors, sampling=False, trigger="final_integrity")

    # ---------------------------------------------------------- lifecycle ---
    def _ensure_thread_locked(self) -> None:
        if self.thread is None or not self.thread.is_alive():
            if self.status in ("finished", "error", "stopped"):
                return
            self.stop_flag = False
            self.thread = threading.Thread(target=self._run_loop, daemon=True,
                                           name=f"live-{self.session_id}")
            self.thread.start()

    def start(self) -> "LiveSession":
        with self.cond:
            self.status = "running"
            self.paused = False
            self._ensure_thread_locked()
        return self

    def pause(self) -> None:
        with self.cond:
            self.paused = True
            self.status = "paused"
            self.cond.notify_all()

    def resume(self) -> None:
        with self.cond:
            self.paused = False
            self.step_budget = 0
            if self.status == "paused":
                self.status = "running"
            self._ensure_thread_locked()
            self.cond.notify_all()

    def step(self, n: int = 1) -> None:
        with self.cond:
            self.paused = True
            self.step_budget += max(1, int(n))
            if self.status == "running":
                self.status = "paused"
            self._ensure_thread_locked()
            self.cond.notify_all()

    def set_speed(self, speed: float) -> float:
        with self.cond:
            self.speed = max(0.05, min(float(speed), 10000.0))
            self.cond.notify_all()
            return self.speed

    def reset(self) -> None:
        with self.cond:
            self.stop_flag = True
            self.cond.notify_all()
        th = self.thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=3.0)
        self._build()
        self.start()

    def stop(self) -> None:
        with self.cond:
            self.stop_flag = True
            self.cond.notify_all()
        th = self.thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=3.0)
        self.status = "stopped"

    def _finish(self, status: str = "finished") -> None:
        with self.cond:
            if self.status != "error":
                self.status = status
            self._emit("simulation_finished", status=self.status,
                       sim_time=float(self.env.now))
            self.cond.notify_all()

    def _run_loop(self) -> None:
        last_t = float(self.env.now)
        step_count = 0
        try:
            while True:
                with self.cond:
                    while self.paused and self.step_budget <= 0 and not self.stop_flag:
                        self.cond.wait(timeout=0.2)
                    if self.stop_flag:
                        return
                    manual_step = self.paused and self.step_budget > 0
                next_t = self.env.peek()
                if next_t == float("inf") or next_t > self.duration + 1e-9:
                    self._finish("finished")
                    return
                self.env.step()
                step_count += 1
                with self.cond:
                    if manual_step and self.step_budget > 0:
                        self.step_budget -= 1
                    now = float(self.env.now)
                    self.cond.notify_all()
                if not manual_step:
                    if now > last_t:
                        dt = now - last_t
                        if self.speed > 0:
                            sleep_s = min(dt / self.speed, 0.25)
                            if sleep_s > 0:
                                time.sleep(sleep_s)
                    elif step_count % 100 == 0:
                        time.sleep(0.001)
                last_t = now
        except Exception as exc:  # pragma: no cover - defensive
            with self.cond:
                self.status = "error"
                self._emit("simulation_error", error=repr(exc))
                self.cond.notify_all()

    # -------------------------------------------------------------- queries --
    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            recent = [self.records[k] for k in self.record_order[-250:]]
            gw = self.gateway
            return {
                "session_id": self.session_id,
                "scenario": self.scenario,
                "status": self.status,
                "paused": self.paused,
                "speed": self.speed,
                "time": float(self.env.now),
                "duration_s": self.duration,
                "warmup_s": self.warmup,
                "seed": self.seed,
                "strategy": self.strategy,
                "policy": self.policy,
                "gateway": {
                    "queueing_enabled": bool(gw.queueing_enabled),
                    "service_rate_rec_s": gw.service_rate_rec_s,
                    "queue_capacity": gw.queue_capacity,
                    "queue_len": gw.queue_len,
                    "queue_max_len": int(gw.queue_max_len),
                    "batch_size": gw.batch_size,
                    "interval_s": gw.interval_s,
                    "queue_retries": int(gw.queue_retries),
                },
                "stats": dict(self.stats),
                "queue_len": gw.queue_len,
                "devices": list(self.devices.values()),
                "batches": list(self.batches.values()),
                "records": recent,
                "record_count": len(self.records),
                "recent_events": self.events[-100:],
                "event_count": len(self.events),
            }

    def get_records(
        self,
        device_id: str | None = None,
        status: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        with self.lock:
            out = []
            for k in self.record_order:
                rec = self.records[k]
                if device_id and rec["device_id"] != device_id:
                    continue
                if status and rec["status"] != status:
                    continue
                out.append(rec)
            total = len(out)
            return {"total": total, "records": copy.deepcopy(out[offset:offset + limit])}

    def get_record(self, leaf: str) -> dict[str, Any] | None:
        with self.lock:
            rec = self._record(leaf)
            return copy.deepcopy(rec) if rec else None

    def get_batch(self, seq: int) -> dict[str, Any] | None:
        with self.lock:
            b = self.batches.get(int(seq))
            return copy.deepcopy(b) if b else None

    def get_device(self, device_id: str) -> dict[str, Any] | None:
        with self.lock:
            d = self.devices.get(device_id)
            if d is None:
                return None
            out = copy.deepcopy(d)
            out["records"] = [
                self.records[k] for k in self.record_order
                if self.records[k]["device_id"] == device_id
            ][-100:]
            return out

    def get_events(self, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        with self.lock:
            if after < 0:
                after = 0
            return copy.deepcopy(self.events[after:after + int(limit)])

    def wait_for_events(self, after: int, timeout: float = 0.5) -> list[dict[str, Any]]:
        with self.cond:
            if self.event_seq <= after and self.status not in ("finished", "error", "stopped"):
                self.cond.wait(timeout=timeout)
            return copy.deepcopy(self.events[after:after + 500])

    def get_timeseries(self) -> dict[str, Any]:
        with self.lock:
            devs = list(self.compromised_ids) if self.scenario in ("s2", "s3") else []
            for d in self.devices.values():
                if d["status"] == "Revoked" and d["device_id"] not in devs:
                    devs.append(d["device_id"])
            rep = reputation_series(self.rep_series, devs, max_points_per_device=200)
            return {
                "queue": self.queue_series[-2000:],
                "throughput": throughput_series(self.accepted_times, bin_s=1.0),
                "reputation": rep,
                "time": float(self.env.now),
            }


class LiveManager:
    def __init__(self):
        self.sessions: dict[str, LiveSession] = {}
        self._lock = threading.Lock()

    def create(self, config: dict, autostart: bool = True) -> LiveSession:
        session = LiveSession(config)
        with self._lock:
            self.sessions[session.session_id] = session
        if autostart:
            session.start()
        else:
            with session.cond:
                session.paused = True
                session.status = "paused"
        return session

    def get(self, session_id: str) -> LiveSession | None:
        with self._lock:
            return self.sessions.get(session_id)

    def remove(self, session_id: str) -> bool:
        with self._lock:
            s = self.sessions.pop(session_id, None)
        if s is not None:
            s.stop()
            return True
        return False

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"session_id": s.session_id, "scenario": s.scenario,
                 "status": s.status, "time": float(s.env.now), "duration_s": s.duration}
                for s in self.sessions.values()
            ]


LIVE_MANAGER = LiveManager()
