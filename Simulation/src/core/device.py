"""Device records: canonical encoding, salt, leaf hash, Ed25519 signature.

Model (README section 6):
    m = encode(ID, t, n, D)                      canonical, deterministic
    h = SHA256(0x00 || r || m)                   leaf, domain-separation prefix
    sigma = Ed25519.Sign(SK, h)
The 0x00 prefix separates leaves from internal Merkle nodes (0x01).
"""
from __future__ import annotations

import hashlib
import random
import struct
import time
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

LEAF_DOMAIN = b"\x00"


def canonical_encode(device_id: str, timestamp: float, counter: int, payload: bytes) -> bytes:
    """Deterministic, unambiguous encoding of (ID, t, n, D).

    Length-prefixed strings/bytes and fixed-width numeric fields avoid
    concatenation ambiguity (e.g. ("ab","c") vs ("a","bc")).
    Timestamps are quantised to integer microseconds for portability.
    """
    id_bytes = device_id.encode("utf-8")
    micros = int(round(timestamp * 1_000_000))
    return (
        struct.pack(">I", len(id_bytes))
        + id_bytes
        + struct.pack(">qQI", micros, int(counter), len(payload))
        + payload
    )


def leaf_hash(salt: bytes, message: bytes) -> bytes:
    """h = SHA256(0x00 || r || m)."""
    return hashlib.sha256(LEAF_DOMAIN + salt + message).digest()


def derive_seed_int(seed: int, label: str) -> int:
    """Stable (platform-independent) integer seed derived from (seed, label)."""
    digest = hashlib.sha256(f"trustchain-sim:{seed}:{label}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass(frozen=True)
class Record:
    device_id: str
    timestamp: float
    counter: int
    payload: bytes
    salt: bytes
    leaf: bytes  # h, the signed digest
    signature: bytes

    def message(self) -> bytes:
        return canonical_encode(self.device_id, self.timestamp, self.counter, self.payload)


@dataclass
class Device:
    device_id: str
    private_key: Ed25519PrivateKey
    public_key_bytes: bytes
    counter: int = 0
    sign_cpu_s: float = 0.0  # real measured signing time
    _salt_rng: random.Random = None  # type: ignore[assignment]

    @classmethod
    def from_seed(cls, device_id: str, seed: int) -> "Device":
        material = hashlib.sha256(
            f"trustchain-device:{seed}:{device_id}".encode("utf-8")
        ).digest()
        sk = Ed25519PrivateKey.from_private_bytes(material)
        rng = random.Random(derive_seed_int(seed, f"salt:{device_id}"))
        return cls(
            device_id=device_id,
            private_key=sk,
            public_key_bytes=sk.public_key().public_bytes_raw(),
            _salt_rng=rng,
        )

    def make_record(
        self,
        timestamp: float,
        payload: bytes | None = None,
        counter_delta: int = 1,
        timestamp_offset: float = 0.0,
    ) -> Record:
        self.counter += int(counter_delta)
        if payload is None:
            payload = f"sensor:{self.device_id}:{self.counter}".encode("utf-8")
        ts = float(timestamp) + float(timestamp_offset)
        msg = canonical_encode(self.device_id, ts, self.counter, payload)
        salt = self._salt_rng.randbytes(16)
        h = leaf_hash(salt, msg)
        t0 = time.perf_counter()
        sig = self.private_key.sign(h)
        self.sign_cpu_s += time.perf_counter() - t0
        return Record(
            device_id=self.device_id,
            timestamp=ts,
            counter=self.counter,
            payload=payload,
            salt=salt,
            leaf=h,
            signature=sig,
        )


def verify_record(public_key_bytes: bytes, record: Record) -> bool:
    """Verify Ed25519 signature over the leaf hash. False on any tampering."""
    # Recompute the leaf from the record fields so a modified payload,
    # counter, timestamp or salt cannot reuse the original signature.
    recomputed = leaf_hash(record.salt, record.message())
    if recomputed != record.leaf:
        return False
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        pub = Ed25519PublicKey.from_public_bytes(public_key_bytes)
        pub.verify(record.signature, recomputed)
        return True
    except (InvalidSignature, ValueError):
        return False
