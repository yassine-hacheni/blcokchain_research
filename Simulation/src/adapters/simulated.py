"""Adapter around the simulated ledger model (NOT a real blockchain)."""
from __future__ import annotations

from typing import Any

from src.adapters.base import AnchorResult
from src.core.ledger import AnchorTx, SimulatedLedger


class SimulatedAdapter:
    """Submit/query anchors against ``SimulatedLedger`` (simulation model)."""

    mode = "simulated"

    def __init__(
        self,
        ledger: SimulatedLedger | None = None,
        *,
        seed: int = 0,
        default_median_s: float = 0.8,
        default_sigma: float = 0.5,
    ):
        self.ledger = ledger if ledger is not None else SimulatedLedger(seed=seed)
        self.default_median_s = float(default_median_s)
        self.default_sigma = float(default_sigma)
        self._submitted_seq: set[int] = set()

    def submit_anchor(
        self,
        seq: int,
        root_hex: str,
        n_records: int,
        sealed_at: float,
        gateway_id: str,
        gateway_signature_hex: str | None = None,
        timestamp_override: float | None = None,
    ) -> AnchorResult:
        try:
            root = bytes.fromhex(root_hex)
        except ValueError as exc:
            return AnchorResult(seq=int(seq), root_hex=root_hex, mode=self.mode, ok=False,
                                committed=False, error=f"invalid root_hex: {exc}")
        if len(root) != 32:
            return AnchorResult(seq=int(seq), root_hex=root_hex, mode=self.mode, ok=False,
                                committed=False, error="root_hex must be 32 bytes")
        seq = int(seq)
        if seq in self._submitted_seq:
            return AnchorResult(seq=seq, root_hex=root_hex, mode=self.mode, ok=False,
                                committed=False, error="anchor seq already exists")
        sealed_at = float(timestamp_override if timestamp_override is not None else sealed_at)
        schedule = self.ledger.schedule_commit(
            sealed_at,
            default_median_s=self.default_median_s,
            default_sigma=self.default_sigma,
        )
        committed = bool(schedule.committed and schedule.committed_at is not None)
        committed_at = float(schedule.committed_at) if committed else float("inf")
        anchor = AnchorTx(
            seq=seq, root=root, n_records=int(n_records), sealed_at=sealed_at,
            committed_at=committed_at, gateway_id=gateway_id,
            leaf_keys=(), committed=committed, attempts=schedule.attempts,
            failed_attempts=schedule.failed_attempts,
            unavailable_wait_s=schedule.unavailable_wait_s,
        )
        anchor.signature = bytes.fromhex(gateway_signature_hex or "")
        self.ledger.commit(anchor)
        self._submitted_seq.add(seq)
        latency = (committed_at - sealed_at) if committed else None
        return AnchorResult(
            seq=seq, root_hex=root_hex, mode=self.mode, ok=True, committed=committed,
            commit_latency_s=latency, tx_id=f"sim-{seq}", raw={
                "attempts": schedule.attempts,
                "failed_attempts": schedule.failed_attempts,
                "unavailable_wait_s": schedule.unavailable_wait_s,
                "note": "simulated ledger model — not a deployed Fabric transaction",
            },
        )

    def get_anchor(self, seq: int) -> dict[str, Any] | None:
        for a in self.ledger.anchors:
            if a.seq == int(seq):
                return {
                    "seq": a.seq, "root_hex": a.root.hex(), "n_records": a.n_records,
                    "sealed_at": a.sealed_at,
                    "committed": bool(a.committed),
                    "committed_at": a.committed_at if a.committed else None,
                    "mode": self.mode,
                }
        return None

    def health(self) -> bool:
        return True
