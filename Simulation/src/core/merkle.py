"""Merkle tree with domain separation (leaves 0x00, internal nodes 0x01).

Leaves are the 32-byte digests produced by ``device.leaf_hash``.
Odd levels duplicate the last node (paired with itself).
"""
from __future__ import annotations

import hashlib

LEAF_DOMAIN = b"\x00"
NODE_DOMAIN = b"\x01"
EMPTY_ROOT = hashlib.sha256(b"").digest()


def hash_leaf(data: bytes) -> bytes:
    return hashlib.sha256(LEAF_DOMAIN + data).digest()


def hash_node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(NODE_DOMAIN + left + right).digest()


class MerkleTree:
    def __init__(self, leaves: list[bytes]):
        self.leaves = list(leaves)
        self.levels: list[list[bytes]] = [list(leaves)]
        while len(self.levels[-1]) > 1:
            lvl = self.levels[-1]
            nxt = []
            for i in range(0, len(lvl), 2):
                left = lvl[i]
                right = lvl[i + 1] if i + 1 < len(lvl) else lvl[i]
                nxt.append(hash_node(left, right))
            self.levels.append(nxt)

    @property
    def root(self) -> bytes:
        if not self.leaves:
            return EMPTY_ROOT
        return self.levels[-1][0]

    def proof(self, index: int) -> list[tuple[bytes, str]]:
        """Inclusion proof: list of (sibling_hash, sibling_side) where
        side is 'L'/'R' = side on which the sibling sits."""
        if not (0 <= index < len(self.leaves)):
            raise IndexError(index)
        out: list[tuple[bytes, str]] = []
        idx = index
        for lvl in self.levels[:-1]:
            if idx % 2 == 0:
                sib_idx, side = idx + 1, "R"
            else:
                sib_idx, side = idx - 1, "L"
            sibling = lvl[sib_idx] if sib_idx < len(lvl) else lvl[idx]
            out.append((sibling, side))
            idx //= 2
        return out

    @staticmethod
    def verify(leaf: bytes, proof: list[tuple[bytes, str]], root: bytes) -> bool:
        cur = leaf
        for sibling, side in proof:
            cur = hash_node(sibling, cur) if side == "L" else hash_node(cur, sibling)
        return cur == root


def build_root(leaves: list[bytes]) -> bytes:
    return MerkleTree(leaves).root
