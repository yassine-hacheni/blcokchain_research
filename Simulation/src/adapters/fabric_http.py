"""HTTP adapter for the real Hyperledger Fabric prototype service.

The service lives in ``fabric/service/app.py`` and submits real transactions
through the Fabric Gateway client.  This adapter is optional: the SimPy
simulation never requires a Fabric network.  If the service is unavailable,
methods return an error result instead of silently falling back to the
simulated ledger.
"""
from __future__ import annotations

import os
from typing import Any

from src.adapters.base import AnchorResult


class FabricAdapter:
    mode = "fabric"

    def __init__(self, base_url: str | None = None, timeout_s: float = 30.0):
        self.base_url = (base_url or os.environ.get("FABRIC_SERVICE_URL", "http://127.0.0.1:8100")).rstrip("/")
        self.timeout_s = float(timeout_s)

    def _client(self):
        import httpx

        return httpx.Client(base_url=self.base_url, timeout=self.timeout_s)

    def health(self) -> bool:
        try:
            with self._client() as c:
                r = c.get("/health")
                return bool(r.status_code == 200 and r.json().get("ok", False))
        except Exception:
            return False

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
        payload = {
            "seq": int(seq),
            "root_hex": str(root_hex),
            "n_records": int(n_records),
            "sealed_at": float(timestamp_override if timestamp_override is not None else sealed_at),
            "gateway_id": str(gateway_id),
            "gateway_signature_hex": gateway_signature_hex,
        }
        try:
            import httpx

            with self._client() as c:
                r = c.post("/anchor", json=payload)
            data = {}
            try:
                data = r.json()
            except Exception:
                data = {"detail": r.text}
            if r.status_code >= 400:
                return AnchorResult(seq=int(seq), root_hex=root_hex, mode=self.mode, ok=False,
                                    committed=False, error=str(data.get("detail", data)), raw=data)
            return AnchorResult(
                seq=int(seq), root_hex=root_hex, mode=self.mode, ok=True,
                committed=bool(data.get("committed", True)),
                commit_latency_s=data.get("commit_latency_s", data.get("latency_s")),
                tx_id=data.get("tx_id"),
                block_number=data.get("block_number"),
                raw=data,
            )
        except Exception as exc:
            return AnchorResult(seq=int(seq), root_hex=root_hex, mode=self.mode, ok=False,
                                committed=False, error=f"fabric service unavailable: {exc}")

    def get_anchor(self, seq: int) -> dict[str, Any] | None:
        try:
            with self._client() as c:
                r = c.get(f"/anchor/{int(seq)}")
            if r.status_code == 404:
                return None
            if r.status_code >= 400:
                return None
            return r.json()
        except Exception:
            return None
