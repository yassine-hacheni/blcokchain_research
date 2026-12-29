"""Common ledger-adapter protocol and result type."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass
class AnchorResult:
    seq: int
    root_hex: str
    mode: str  # "simulated" | "fabric"
    ok: bool
    committed: bool
    commit_latency_s: float | None = None
    tx_id: str | None = None
    block_number: int | None = None
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class LedgerAdapter(Protocol):
    mode: str

    def submit_anchor(
        self,
        seq: int,
        root_hex: str,
        n_records: int,
        sealed_at: float,
        gateway_id: str,
        gateway_signature_hex: str | None = None,
        timestamp_override: float | None = None,
    ) -> AnchorResult: ...

    def get_anchor(self, seq: int) -> dict[str, Any] | None: ...

    def health(self) -> bool: ...
