"""Auditor: verifies anchored roots against the off-chain store.

Strategies supported by the scenarios:
  * periodic full audit: recompute roots of every committed anchor;
  * verify after commit: full check of each batch when its anchor commits;
  * random sampling: pick a fraction of records and verify their inclusion
    proofs against the anchored root;
  * on-demand: full verification triggered at configured request times.

The auditor measures workload (records / proofs checked), real CPU time of
the audit call (``perf_counter``) and separates commit time, polling time and
actual detection time in the scenario code.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from src.core.ledger import AnchorTx, SimulatedLedger
from src.core.merkle import MerkleTree
from src.core.offchain import OffchainStore


@dataclass
class AuditOutcome:
    detected: bool
    batch_seq: int | None
    checked: int  # number of batches checked
    records_checked: int = 0
    proofs_checked: int = 0
    cpu_s: float = 0.0
    detected_batches: list[int] = field(default_factory=list)


class Auditor:
    def __init__(self, ledger: SimulatedLedger, offchain: OffchainStore):
        self.ledger = ledger
        self.offchain = offchain
        self._reported: set[int] = set()
        self._key_trees: dict[int, MerkleTree] = {}
        self.total_records_checked = 0
        self.total_proofs_checked = 0
        self.total_batches_checked = 0
        self.total_audit_cpu_s = 0.0
        self.n_audits = 0

    # -- low-level checks --------------------------------------------------
    def _full_check(self, anchor: AnchorTx) -> tuple[bool, int, int]:
        """Recompute all leaves and compare the Merkle root. Returns (ok, records, proofs)."""
        leaves = self.offchain.recomputed_leaves(anchor.leaf_keys)
        n = len(anchor.leaf_keys)
        if leaves is None:
            return False, n, 0
        tree = MerkleTree(leaves)
        if tree.root != anchor.root:
            return False, n, 0
        if leaves:
            proof = tree.proof(0)
            if not MerkleTree.verify(leaves[0], proof, anchor.root):
                return False, n, 1
            return True, n, 1
        return True, n, 0

    def verify_batch(self, anchor: AnchorTx) -> bool:
        ok, _, _ = self._full_check(anchor)
        return ok

    def _key_tree(self, anchor: AnchorTx) -> MerkleTree:
        tree = self._key_trees.get(anchor.seq)
        if tree is None:
            tree = MerkleTree(list(anchor.leaf_keys))
            self._key_trees[anchor.seq] = tree
        return tree

    def _proof_check(self, anchor: AnchorTx, idx: int) -> bool:
        key = anchor.leaf_keys[idx]
        recomputed = self.offchain.recomputed_leaf(key)
        if recomputed is None:
            return False
        tree = self._key_tree(anchor)
        proof = tree.proof(idx)
        return MerkleTree.verify(recomputed, proof, anchor.root)

    def verify_inclusion(self, leaf_key: bytes, anchor: AnchorTx) -> bool:
        if leaf_key not in anchor.leaf_keys:
            return False
        idx = anchor.leaf_keys.index(leaf_key)
        return self._proof_check(anchor, idx)

    # -- audit strategies --------------------------------------------------
    def _record_stats(self, batch_count: int, records: int, proofs: int, cpu_s: float) -> None:
        self.total_batches_checked += batch_count
        self.total_records_checked += records
        self.total_proofs_checked += proofs
        self.total_audit_cpu_s += cpu_s
        self.n_audits += 1

    def audit_full(self, anchors: list[AnchorTx]) -> AuditOutcome:
        """Full verification of every supplied anchor (re-checks previously audited ones)."""
        t0 = time.perf_counter()
        records = proofs = batches = 0
        detected_batches: list[int] = []
        for anchor in anchors:
            ok, r, p = self._full_check(anchor)
            batches += 1
            records += r
            proofs += p
            if not ok:
                detected_batches.append(anchor.seq)
                self._reported.add(anchor.seq)
        cpu = time.perf_counter() - t0
        self._record_stats(batches, records, proofs, cpu)
        first = detected_batches[0] if detected_batches else None
        return AuditOutcome(
            detected=bool(detected_batches), batch_seq=first, checked=batches,
            records_checked=records, proofs_checked=proofs, cpu_s=cpu,
            detected_batches=detected_batches,
        )

    def audit_sampling(
        self,
        anchors: list[AnchorTx],
        rng: np.random.Generator,
        fraction: float,
    ) -> AuditOutcome:
        """Verify a random subset of records using inclusion proofs."""
        t0 = time.perf_counter()
        fraction = min(1.0, max(0.0, float(fraction)))
        records = proofs = batches = 0
        detected_batches: list[int] = []
        for anchor in anchors:
            n = len(anchor.leaf_keys)
            if n == 0:
                continue
            batches += 1
            k = min(n, max(1, int(round(fraction * n)))) if fraction > 0 else 0
            if k == 0:
                continue
            idxs = rng.choice(n, size=k, replace=False)
            ok = True
            for idx in idxs:
                records += 1
                proofs += 1
                if not self._proof_check(anchor, int(idx)):
                    ok = False
            if not ok:
                detected_batches.append(anchor.seq)
                self._reported.add(anchor.seq)
        cpu = time.perf_counter() - t0
        self._record_stats(batches, records, proofs, cpu)
        first = detected_batches[0] if detected_batches else None
        return AuditOutcome(
            detected=bool(detected_batches), batch_seq=first, checked=batches,
            records_checked=records, proofs_checked=proofs, cpu_s=cpu,
            detected_batches=detected_batches,
        )

    def audit(self, sim_time: float, anchors: list[AnchorTx] | None = None) -> AuditOutcome:
        """Backwards-compatible full audit of committed anchors at ``sim_time``."""
        if anchors is None:
            anchors = self.ledger.anchors_committed_at(float(sim_time))
        return self.audit_full(anchors)
