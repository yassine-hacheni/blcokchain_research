"""Attack injector and ground-truth labels.

Labels are recorded here, independently of gateway/system logs
(README section 2, 'verite terrain independante'): the injector logs
tamper/compromise/malicious events when it creates them, and scenario
scoring reads these labels — never the gateway's own counters.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from src.core.device import derive_seed_int
from src.core.offchain import OffchainStore

VIOLATION_TYPES = ("timestamp", "counter_gap", "policy", "burst")


@dataclass
class GroundTruthEvent:
    kind: str  # tamper | compromise | malicious_record
    timestamp: float
    device_id: str | None = None
    leaf_hex: str | None = None
    detail: str = ""


@dataclass
class AttackInjector:
    seed: int
    labels: list[GroundTruthEvent] = field(default_factory=list)
    _rng: random.Random = field(init=False)

    def __post_init__(self):
        self._rng = random.Random(derive_seed_int(self.seed, "injector"))

    # timings (each chosen from a dedicated stream so paired runs share them)
    def choose_compromise_time(self, low_s: float, high_s: float) -> float:
        rng = random.Random(derive_seed_int(self.seed, "compromise-time"))
        return rng.uniform(float(low_s), float(high_s))

    def choose_compromised_device(self, device_ids: list[str]) -> str:
        rng = random.Random(derive_seed_int(self.seed, "compromise-device"))
        return rng.choice(device_ids)

    def choose_compromised_plan(
        self,
        device_ids: list[str],
        count: int,
        low_s: float,
        high_s: float,
    ) -> list[tuple[str, float]]:
        """Deterministic plan of (device_id, t_compromise) pairs.

        Paired strategies/scenarios with the same seed get the same compromised
        devices and times (ground-truth plan independent of the system under test).
        """
        count = max(0, min(int(count), len(device_ids)))
        if count == 0:
            return []
        rng = random.Random(derive_seed_int(self.seed, "compromise-plan"))
        chosen = rng.sample(device_ids, count)
        plan = []
        for i, dev in enumerate(chosen):
            trng = random.Random(derive_seed_int(self.seed, f"compromise-time:{i}"))
            plan.append((dev, trng.uniform(float(low_s), float(high_s))))
        return plan

    def choose_tamper_time(self, duration_s: float, frac_low: float, frac_high: float) -> float:
        rng = random.Random(derive_seed_int(self.seed, "tamper-time"))
        return rng.uniform(frac_low * duration_s, frac_high * duration_s)

    def choose_tamper_times(
        self, duration_s: float, frac_low: float, frac_high: float, count: int
    ) -> list[float]:
        rng = random.Random(derive_seed_int(self.seed, "tamper-times"))
        lo, hi = frac_low * duration_s, frac_high * duration_s
        return sorted(rng.uniform(lo, hi) for _ in range(max(0, int(count))))

    def tamper_leaf(
        self,
        store: OffchainStore,
        leaf: bytes,
        sim_time: float,
        field: str = "payload",
        detail: str | None = None,
    ) -> GroundTruthEvent | None:
        """Tamper a specific stored record field and log the ground-truth label."""
        stored = store.get(leaf)
        if stored is None:
            return None
        dev_id = stored.device_id
        if not store.tamper_field(leaf, field):
            return None
        ev = GroundTruthEvent(
            "tamper", float(sim_time), device_id=dev_id, leaf_hex=leaf.hex(),
            detail=detail or f"{field}_modified_in_store",
        )
        self.labels.append(ev)
        return ev

    def choose_violation(self, violation_prob: float) -> str | None:
        if self._rng.random() >= float(violation_prob):
            return None
        return self._rng.choice(VIOLATION_TYPES)

    # ground-truth recording
    def record_compromise(self, device_id: str, t: float) -> GroundTruthEvent:
        ev = GroundTruthEvent("compromise", float(t), device_id=device_id)
        self.labels.append(ev)
        return ev

    def record_malicious(self, device_id: str, t: float, violation_type: str | None) -> GroundTruthEvent:
        ev = GroundTruthEvent(
            "malicious_record", float(t),
            device_id=device_id, detail=violation_type or "none",
        )
        self.labels.append(ev)
        return ev

    def tamper_random_record(self, store: OffchainStore, sim_time: float) -> GroundTruthEvent | None:
        """Attack A2: modify a payload in the off-chain store.

        Targets the most recently stored record (a just-written record,
        typically still in the open batch). Tampering an old, already
        anchored record would be caught at the next audit tick <= A
        regardless of B/T, hiding the batching trade-off under study;
        the latest-record target makes detection wait for that batch
        to seal, commit, and be audited.
        """
        leaves = store.leaves_in_order
        if not leaves:
            return None
        leaf = leaves[-1]
        stored = store.get(leaf)
        new_payload = b"TAMPERED:" + (stored.payload if stored else b"")
        store.tamper(leaf, new_payload)
        ev = GroundTruthEvent(
            "tamper", float(sim_time),
            device_id=stored.device_id if stored else None,
            leaf_hex=leaf.hex(), detail="payload_modified_in_store",
        )
        self.labels.append(ev)
        return ev

    def malicious_labels(self) -> list[GroundTruthEvent]:
        return [e for e in self.labels if e.kind == "malicious_record"]

    def tamper_events(self) -> list[GroundTruthEvent]:
        return [e for e in self.labels if e.kind == "tamper"]
