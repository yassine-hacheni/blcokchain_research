"""Gateway: verification, freshness, queueing, batching, anchoring, reputation.

Acceptance (README section 6): signature valid, credential active,
counter strictly increasing, timestamp inside the freshness window.
Soft violations (counter gap, policy payload, burst) do NOT reject the
record — they feed the reputation score x_i(t) in [0,1] — so a
compromised device's correctly-signed malicious records are *accepted*
until quarantine. Hard failures (bad signature, replay, stale, revoked)
reject the record and also count as a violation.

Reputation: EWMA S <- alpha*S + (1-alpha)*x (or a sliding-window mean);
quarantine when S < tau.  Violation severity weights scale x = 1 - severity.
An optional adaptive threshold derives tau from the fleet score distribution.

Gateway capacity/queueing: when ``service_rate_rec_s`` is set, records are
enqueued (optionally bounded by ``queue_capacity``) and a SimPy worker
processes one record every ``1/service_rate_rec_s`` seconds.  Callers handle
overflow / backpressure via ``enqueue`` + retry helpers in scenarios.common.
The legacy synchronous path (``service_rate_rec_s=None``) is kept for tests.
"""
from __future__ import annotations

import hashlib
import math
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
import simpy
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.core.device import Record, derive_seed_int, verify_record
from src.core.ledger import AnchorTx, SimulatedLedger, sample_lognormal_median
from src.core.merkle import MerkleTree
from src.core.offchain import OffchainStore

POLICY_PAYLOAD_PREFIX = b"POLICY:"
REVOCATION_POLICIES = ("anchor_all", "reject_pending", "anchor_mark_revoked")


@dataclass
class SubmitResult:
    accepted: bool
    reason: str
    violation: bool
    reputation: float


def violation_kind(reason: str) -> str:
    if "counter_gap" in reason:
        return "counter_gap"
    if "policy" in reason:
        return "policy"
    if "burst" in reason:
        return "burst"
    if "stale" in reason or "timestamp" in reason:
        return "timestamp"
    if "replay" in reason:
        return "replay"
    if "signature" in reason:
        return "signature"
    if "revoked" in reason:
        return "revoked"
    return "other"


DEFAULT_SEVERITY_WEIGHTS = {
    "timestamp": 1.0,
    "counter_gap": 1.0,
    "policy": 1.0,
    "burst": 1.0,
    "replay": 1.0,
    "signature": 1.0,
    "revoked": 1.0,
    "other": 1.0,
}


class Gateway:
    def __init__(
        self,
        ledger: SimulatedLedger,
        offchain: OffchainStore,
        env=None,
        batch_size: int = 50,
        interval_s: float | None = 15.0,
        timestamp_window_s: float = 30.0,
        anchor_median_s: float = 0.8,
        anchor_sigma: float = 0.5,
        reputation_enabled: bool = False,
        alpha: float = 0.9,
        tau: float = 0.7,
        burst_limit: int = 5,
        burst_window_s: float = 1.0,
        gateway_id: str = "gateway-1",
        seed: int = 0,
        enable_anchoring: bool = True,
        on_seal=None,
        on_revoke=None,
        # --- gateway capacity / queueing ---
        service_rate_rec_s: float | None = None,
        queue_capacity: int | None = None,
        backpressure: bool = True,
        max_retries: int = 2,
        retry_delay_s: float = 0.05,
        # --- reputation variants ---
        reputation_method: str = "ewma",
        sliding_window_size: int = 20,
        severity_weights: dict | None = None,
        adaptive_tau: bool = False,
        adaptive_tau_k: float = 2.0,
        adaptive_tau_min: float = 0.3,
        adaptive_tau_max: float = 0.9,
        # --- revocation policy (S3) ---
        revocation_policy: str = "anchor_all",
        # --- instrumentation hooks ---
        on_event=None,
        on_violation=None,
        on_pending_decision=None,
        on_reputation=None,
    ):
        self.ledger = ledger
        self.offchain = offchain
        self.env = env
        self.batch_size = int(batch_size)
        self.interval_s = interval_s
        self.timestamp_window_s = float(timestamp_window_s)
        self.anchor_median_s = float(anchor_median_s)
        self.anchor_sigma = float(anchor_sigma)
        self.reputation_enabled = bool(reputation_enabled)
        self.alpha = float(alpha)
        self.tau = float(tau)
        self.burst_limit = int(burst_limit)
        self.burst_window_s = float(burst_window_s)
        self.gateway_id = gateway_id
        self.enable_anchoring = bool(enable_anchoring)
        self.on_seal = on_seal
        self.on_revoke = on_revoke

        self.service_rate_rec_s = service_rate_rec_s
        self.queueing_enabled = service_rate_rec_s is not None
        self.queue_capacity = int(queue_capacity) if queue_capacity is not None else None
        self.backpressure = bool(backpressure)
        self.max_retries = int(max_retries)
        self.retry_delay_s = float(retry_delay_s)

        self.reputation_method = str(reputation_method)
        if self.reputation_method not in ("ewma", "sliding_window"):
            raise ValueError(f"unknown reputation method: {self.reputation_method!r}")
        self.sliding_window_size = int(sliding_window_size)
        weights = dict(DEFAULT_SEVERITY_WEIGHTS)
        if severity_weights:
            weights.update({str(k): float(v) for k, v in severity_weights.items()})
        self.severity_weights = weights
        self.adaptive_tau = bool(adaptive_tau)
        self.adaptive_tau_k = float(adaptive_tau_k)
        self.adaptive_tau_min = float(adaptive_tau_min)
        self.adaptive_tau_max = float(adaptive_tau_max)

        if revocation_policy not in REVOCATION_POLICIES:
            raise ValueError(f"unknown revocation policy: {revocation_policy!r}")
        self.revocation_policy = revocation_policy

        self.on_event = on_event
        self.on_violation = on_violation
        self.on_pending_decision = on_pending_decision
        self.on_reputation = on_reputation

        material = hashlib.sha256(
            f"trustchain-gateway:{seed}:{gateway_id}".encode("utf-8")
        ).digest()
        self._sk = Ed25519PrivateKey.from_private_bytes(material)
        self._anchor_rng = np.random.default_rng(derive_seed_int(seed, "anchor-latency"))

        self.pending: list[Record] = []
        self.pending_receive: list[float] = []
        self.batch_start: float | None = None
        self.batch_seq = 0
        self.last_counter: dict[str, int] = {}
        self.reputation: dict[str, float] = {}
        self.reputation_history: dict[str, list[tuple[float, float]]] = {}
        self._reputation_windows: dict[str, deque] = {}
        self.quarantined: set[str] = set()
        self.revoked_at: dict[str, float] = {}
        self._arrivals: dict[str, deque] = {}
        self.verify_cpu_s = 0.0
        self.merkle_cpu_s = 0.0
        self.sign_cpu_s = 0.0

        self._queue = simpy.Store(env) if (self.queueing_enabled and env is not None) else None
        self.queue_samples: list[tuple[float, int]] = []
        self.queue_wait_times: list[float] = []
        self.queue_wait_events: list[tuple[float, float]] = []
        self.queue_max_len = 0
        self.queue_retries = 0

        self.anchor_records: dict[int, list[Record]] = {}
        self.pending_rejected_leaves: set[bytes] = set()

        self.stats: dict[str, int] = {
            "submitted": 0,
            "enqueued": 0,
            "accepted": 0,
            "rejected_revoked": 0,
            "rejected_signature": 0,
            "rejected_replay": 0,
            "rejected_stale": 0,
            "accepted_with_violation": 0,
            "rejected_queue_full": 0,
            "dropped_no_retry": 0,
            "pending_rejected": 0,
        }

    # -- event helper -------------------------------------------------------
    def _emit(self, kind: str, **payload) -> None:
        if self.on_event is not None:
            self.on_event(kind, payload)

    @property
    def queue_len(self) -> int:
        return len(self._queue.items) if self._queue is not None else 0

    # -- SimPy batch timer + queue worker ----------------------------------
    def start(self) -> None:
        if self.env is None:
            return
        if self.queueing_enabled:
            self.env.process(self._worker())
        if self.enable_anchoring and self.interval_s:
            self.env.process(self._timer())

    def _worker(self):
        assert self.env is not None and self._queue is not None
        env = self.env
        proc_time = 1.0 / float(self.service_rate_rec_s)
        while True:
            item = yield self._queue.get()
            enq_time, record, retries, on_result = item
            start = env.now
            wait = float(start - enq_time)
            self.queue_wait_times.append(wait)
            self.queue_wait_events.append((float(start), wait))
            self.queue_samples.append((float(start), len(self._queue.items)))
            self._emit(
                "record_dequeued",
                record=record, wait_s=wait, queue_len=len(self._queue.items),
            )
            yield env.timeout(proc_time)
            finish = env.now
            res = self._submit_core(record, finish, receive_time=enq_time)
            self._emit(
                "record_processed",
                record=record, result=res, wait_s=wait,
                service_s=proc_time, finish_s=float(finish),
                retries=retries,
            )
            if on_result is not None:
                on_result(record, res, float(enq_time), float(start), float(finish))

    def enqueue(self, record: Record, sim_time: float, on_result=None, retries: int = 0) -> bool:
        """Submit a record to the gateway queue. False means queue overflow."""
        if self._queue is None:
            raise RuntimeError("gateway queueing is not enabled (needs service_rate_rec_s and env)")
        sim_time = float(sim_time)
        if self.queue_capacity is not None and len(self._queue.items) >= self.queue_capacity:
            self.stats["rejected_queue_full"] += 1
            self._emit("record_dropped", record=record, reason="queue_full", t=sim_time)
            return False
        self._queue.put((sim_time, record, int(retries), on_result))
        self.stats["enqueued"] += 1
        qlen = len(self._queue.items)
        self.queue_max_len = max(self.queue_max_len, qlen)
        self.queue_samples.append((sim_time, qlen))
        self._emit("record_enqueued", record=record, queue_len=qlen, t=sim_time)
        return True

    def _timer(self):
        env = self.env
        while True:
            if not self.pending:
                yield env.timeout(0.05)
                continue
            deadline = (self.batch_start or env.now) + float(self.interval_s)
            if env.now >= deadline:
                self._seal_batch(env.now)
                continue
            yield env.timeout(deadline - env.now)
            if self.pending and env.now >= (self.batch_start or env.now):
                # re-check against the (possibly new) batch deadline
                if env.now >= (self.batch_start or env.now) + float(self.interval_s):
                    self._seal_batch(env.now)

    def maybe_seal_on_timeout(self, sim_time: float) -> None:
        if (
            self.pending
            and self.interval_s
            and self.batch_start is not None
            and sim_time - self.batch_start >= float(self.interval_s)
        ):
            self._seal_batch(sim_time)

    # -- reputation / revocation ------------------------------------------
    def effective_tau(self) -> float:
        if not self.adaptive_tau or len(self.reputation) < 3:
            return self.tau
        vals = np.asarray(list(self.reputation.values()), dtype=float)
        tau = float(vals.mean() - self.adaptive_tau_k * vals.std())
        return float(min(self.adaptive_tau_max, max(self.adaptive_tau_min, tau)))

    def severity_for(self, reasons: list[str]) -> float:
        sev = 0.0
        for r in reasons:
            kind = violation_kind(r)
            sev = max(sev, float(self.severity_weights.get(kind, 1.0)))
        return min(1.0, max(0.0, sev))

    def _update_reputation(
        self,
        device_id: str,
        violation: bool,
        sim_time: float,
        reasons: list[str] | None = None,
    ) -> float:
        s = self.reputation.get(device_id, 1.0)
        severity = self.severity_for(reasons or []) if violation else 0.0
        # Violation alerts are exposed to every strategy (manual/periodic
        # operator alerting as well as reputation) using the same observed signal.
        if violation and device_id not in self.quarantined and self.on_violation is not None:
            self.on_violation(device_id, float(sim_time), reasons or [], severity)
        if self.reputation_enabled and device_id not in self.quarantined:
            x = 1.0 - severity
            if self.reputation_method == "sliding_window":
                w = self._reputation_windows.get(device_id)
                if w is None:
                    w = deque(maxlen=self.sliding_window_size)
                    self._reputation_windows[device_id] = w
                w.append(x)
                # Unfilled slots count as clean (1.0), matching the EWMA's initial
                # score of 1.0; otherwise a single violation in a device's first
                # record would give a score of 0 and revoke it immediately.
                size = self.sliding_window_size
                s = float((sum(w) + (size - len(w))) / size)
            else:
                s = self.alpha * s + (1.0 - self.alpha) * x
            self.reputation[device_id] = s
            self.reputation_history.setdefault(device_id, []).append((float(sim_time), float(s)))
            if self.on_reputation is not None:
                self.on_reputation(device_id, float(sim_time), float(s), bool(violation))
            tau_eff = self.effective_tau()
            if s < tau_eff:
                self.revoke_device(device_id, sim_time, reason="reputation")
        else:
            self.reputation[device_id] = s
        return s

    def revoke_device(self, device_id: str, sim_time: float, reason: str) -> bool:
        if device_id in self.quarantined:
            return False
        self.quarantined.add(device_id)
        self.revoked_at[device_id] = float(sim_time)
        self.ledger.revoke(device_id, float(sim_time), reason)
        self._apply_revocation_policy(device_id, float(sim_time))
        self._emit("device_revoked", device_id=device_id, reason=reason, t=float(sim_time))
        if self.on_revoke:
            self.on_revoke(device_id, float(sim_time), reason)
        return True

    def _apply_revocation_policy(self, device_id: str, sim_time: float) -> None:
        if self.revocation_policy == "reject_pending":
            rejected = [r for r in self.pending if r.device_id == device_id]
            if rejected:
                keep = [
                    (r, rt)
                    for r, rt in zip(self.pending, self.pending_receive)
                    if r.device_id != device_id
                ]
                self.pending = [r for r, _ in keep]
                self.pending_receive = [rt for _, rt in keep]
                if not self.pending:
                    self.batch_start = None
                self.pending_rejected_leaves.update(r.leaf for r in rejected)
                self.stats["pending_rejected"] += len(rejected)
                if self.on_pending_decision is not None:
                    self.on_pending_decision(device_id, rejected, "rejected", sim_time)
            self._emit(
                "revocation_policy_applied", policy=self.revocation_policy,
                device_id=device_id, rejected=len(rejected), t=sim_time,
            )
        elif self.revocation_policy == "anchor_mark_revoked":
            self.ledger.flag_in_flight(device_id, sim_time)
            pending_dev = [r for r in self.pending if r.device_id == device_id]
            self._emit(
                "revocation_policy_applied", policy=self.revocation_policy,
                device_id=device_id, marked_pending=len(pending_dev), t=sim_time,
            )
        else:
            self._emit(
                "revocation_policy_applied", policy=self.revocation_policy,
                device_id=device_id, t=sim_time,
            )

    # -- intake ------------------------------------------------------------
    def submit(self, record: Record, sim_time: float) -> SubmitResult:
        return self._submit_core(record, float(sim_time), receive_time=float(sim_time))

    def _submit_core(self, record: Record, sim_time: float, receive_time: float | None = None) -> SubmitResult:
        sim_time = float(sim_time)
        if receive_time is None:
            receive_time = sim_time
        self.stats["submitted"] += 1
        dev = record.device_id
        violation = False
        reason = "accepted"

        pub = self.ledger.public_key(dev)
        if pub is None or not self.ledger.is_active(dev) or dev in self.quarantined:
            self.stats["rejected_revoked"] += 1
            s = self._update_reputation(dev, True, sim_time, ["rejected_revoked"])
            res = SubmitResult(False, "rejected_revoked", True, s)
            self._emit("record_rejected", record=record, reason=res.reason, t=sim_time)
            return res

        t0 = time.perf_counter()
        sig_ok = verify_record(pub, record)
        self.verify_cpu_s += time.perf_counter() - t0
        if not sig_ok:
            self.stats["rejected_signature"] += 1
            s = self._update_reputation(dev, True, sim_time, ["rejected_signature"])
            res = SubmitResult(False, "rejected_signature", True, s)
            self._emit("record_rejected", record=record, reason=res.reason, t=sim_time)
            return res

        if record.counter <= self.last_counter.get(dev, 0):
            self.stats["rejected_replay"] += 1
            s = self._update_reputation(dev, True, sim_time, ["rejected_replay"])
            res = SubmitResult(False, "rejected_replay", True, s)
            self._emit("record_rejected", record=record, reason=res.reason, t=sim_time)
            return res

        if abs(sim_time - record.timestamp) > self.timestamp_window_s:
            self.stats["rejected_stale"] += 1
            # Signature is valid, so the counter is authenticated and
            # consumed: the next in-sequence record is not a gap.
            self.last_counter[dev] = max(self.last_counter.get(dev, 0), record.counter)
            s = self._update_reputation(dev, True, sim_time, ["rejected_stale"])
            res = SubmitResult(False, "rejected_stale", True, s)
            self._emit("record_rejected", record=record, reason=res.reason, t=sim_time)
            return res

        # Soft violations: accepted, but x < 1 for reputation.
        reasons: list[str] = []
        if dev in self.last_counter and record.counter > self.last_counter[dev] + 1:
            violation = True
            reason = "accepted_counter_gap"
            reasons.append("accepted_counter_gap")
        if record.payload.startswith(POLICY_PAYLOAD_PREFIX):
            violation = True
            reason = "accepted_policy_violation"
            reasons.append("accepted_policy_violation")
        arrivals = self._arrivals.setdefault(dev, deque())
        arrivals.append(sim_time)
        while arrivals and sim_time - arrivals[0] > self.burst_window_s:
            arrivals.popleft()
        if len(arrivals) > self.burst_limit:
            violation = True
            reason = "accepted_burst"
            reasons.append("accepted_burst")

        # Accept first; reputation update may revoke the device and a
        # revocation policy (S3) may then reject this still-pending record
        # before its batch is sealed.
        self.last_counter[dev] = record.counter
        self.offchain.put(record)
        if self.batch_start is None:
            self.batch_start = sim_time
        self.pending.append(record)
        self.pending_receive.append(float(receive_time))
        self.stats["accepted"] += 1
        if violation:
            self.stats["accepted_with_violation"] += 1

        s = self._update_reputation(dev, violation, sim_time, reasons)

        res = SubmitResult(True, reason, violation, s)
        self._emit(
            "record_accepted", record=record, reason=reason, violation=violation,
            reputation=s, t=sim_time,
        )
        if self.enable_anchoring and len(self.pending) >= self.batch_size:
            self._seal_batch(sim_time)
        return res

    # -- batching / anchoring ----------------------------------------------
    def _seal_batch(self, sim_time: float) -> AnchorTx | None:
        if not self.pending:
            return None
        records = list(self.pending)
        receives = list(self.pending_receive)
        self.pending, self.pending_receive, self.batch_start = [], [], None
        seq = self.batch_seq
        self.batch_seq += 1
        if not self.enable_anchoring:
            return None

        t0 = time.perf_counter()
        tree = MerkleTree([r.leaf for r in records])
        self.merkle_cpu_s += time.perf_counter() - t0
        root = tree.root

        schedule = self.ledger.schedule_commit(
            float(sim_time),
            default_median_s=self.anchor_median_s,
            default_sigma=self.anchor_sigma,
        )
        committed = schedule.committed
        committed_at = float(schedule.committed_at) if committed and schedule.committed_at is not None else math.inf
        flagged = ()
        if self.revocation_policy == "anchor_mark_revoked":
            flagged = tuple(sorted({r.device_id for r in records if r.device_id in self.revoked_at}))
        anchor = AnchorTx(
            seq=seq,
            root=root,
            n_records=len(records),
            sealed_at=float(sim_time),
            committed_at=committed_at,
            gateway_id=self.gateway_id,
            leaf_keys=tuple(r.leaf for r in records),
            committed=committed,
            attempts=schedule.attempts,
            failed_attempts=schedule.failed_attempts,
            unavailable_wait_s=schedule.unavailable_wait_s,
            flagged_sources=flagged,
        )
        t0 = time.perf_counter()
        anchor.signature = self._sk.sign(anchor.canonical())
        self.sign_cpu_s += time.perf_counter() - t0
        self.ledger.commit(anchor)
        self.anchor_records[seq] = records
        proof_sizes = [len(tree.proof(i)) * 32 for i in range(len(records))]
        self._emit(
            "batch_sealed", anchor=anchor, records=records, proof_sizes=proof_sizes,
            t=float(sim_time),
        )
        if self.on_seal:
            self.on_seal(anchor, records, receives, proof_sizes)
        return anchor

    def flush(self, sim_time: float) -> AnchorTx | None:
        return self._seal_batch(float(sim_time))

    @property
    def cpu_s(self) -> float:
        return self.verify_cpu_s + self.merkle_cpu_s + self.sign_cpu_s
