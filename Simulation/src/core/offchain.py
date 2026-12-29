"""Content-addressed off-chain store, keyed by leaf hash.

Tampering (attack A2) mutates the stored payload under its original key;
recomputing the leaf from stored fields then no longer matches the key
nor the anchored Merkle root.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.core.device import Record, canonical_encode, leaf_hash


@dataclass
class StoredRecord:
    device_id: str
    timestamp: float
    counter: int
    payload: bytes
    salt: bytes
    signature: bytes

    def recomputed_leaf(self) -> bytes:
        msg = canonical_encode(self.device_id, self.timestamp, self.counter, self.payload)
        return leaf_hash(self.salt, msg)

    def serialized_bytes(self) -> int:
        msg = canonical_encode(self.device_id, self.timestamp, self.counter, self.payload)
        return len(msg) + len(self.salt) + len(self.signature) + 32


class OffchainStore:
    def __init__(self):
        self._data: dict[bytes, StoredRecord] = {}
        self._order: list[bytes] = []

    def put(self, record: Record) -> None:
        if record.leaf not in self._data:
            self._order.append(record.leaf)
        self._data[record.leaf] = StoredRecord(
            device_id=record.device_id,
            timestamp=record.timestamp,
            counter=record.counter,
            payload=record.payload,
            salt=record.salt,
            signature=record.signature,
        )

    def get(self, leaf: bytes) -> StoredRecord | None:
        return self._data.get(leaf)

    def tamper(self, leaf: bytes, new_payload: bytes) -> bool:
        stored = self._data.get(leaf)
        if stored is None:
            return False
        stored.payload = new_payload
        return True

    def tamper_field(self, leaf: bytes, field: str) -> bool:
        """Selective tampering of one stored field (payload/timestamp/counter/salt/device_id)."""
        stored = self._data.get(leaf)
        if stored is None:
            return False
        if field == "payload":
            stored.payload = b"TAMPERED:" + stored.payload
        elif field == "timestamp":
            stored.timestamp = float(stored.timestamp) + 123.0
        elif field == "counter":
            stored.counter = int(stored.counter) + 100
        elif field == "salt":
            stored.salt = bytes((b ^ 0xFF) for b in stored.salt)
        elif field == "device_id":
            stored.device_id = stored.device_id + "-x"
        else:
            raise ValueError(f"unknown tamper field: {field!r}")
        return True

    def recomputed_leaf(self, leaf_key: bytes) -> bytes | None:
        stored = self._data.get(leaf_key)
        return None if stored is None else stored.recomputed_leaf()

    def recomputed_leaves(self, leaf_keys) -> list[bytes] | None:
        out = []
        for k in leaf_keys:
            r = self.recomputed_leaf(k)
            if r is None:
                return None
            out.append(r)
        return out

    @property
    def leaves_in_order(self) -> list[bytes]:
        return list(self._order)

    def total_bytes(self) -> int:
        return sum(s.serialized_bytes() for s in self._data.values())

    def __len__(self) -> int:
        return len(self._data)
