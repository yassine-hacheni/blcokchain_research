from src.core.merkle import MerkleTree, hash_leaf, hash_node


def test_inclusion_proof_valid_and_tamper_fails():
    leaves = [hash_leaf(f"record-{i}".encode()) for i in range(8)]
    tree = MerkleTree(leaves)
    for i, leaf in enumerate(leaves):
        assert MerkleTree.verify(leaf, tree.proof(i), tree.root)
    tampered = hash_leaf(b"tampered")
    assert not MerkleTree.verify(tampered, tree.proof(3), tree.root)
    leaves2 = list(leaves)
    leaves2[3] = tampered
    assert MerkleTree(leaves2).root != tree.root


def test_odd_and_single_leaf():
    leaves = [hash_leaf(b"a"), hash_leaf(b"b"), hash_leaf(b"c")]
    tree = MerkleTree(leaves)
    assert MerkleTree.verify(leaves[2], tree.proof(2), tree.root)
    single = MerkleTree([leaves[0]])
    assert single.root == leaves[0]
    assert single.proof(0) == []


def test_domain_separation_leaf_vs_node():
    x, y = b"left-data", b"right-data"
    # A leaf digest can never collide with an internal-node digest construction:
    assert hash_leaf(x) != hash_node(hash_leaf(x), hash_leaf(y))
    # Presenting an internal node as a leaf of a 2-leaf tree fails verification
    # against the root built from the real leaves.
    l0, l1 = hash_leaf(x), hash_leaf(y)
    tree = MerkleTree([l0, l1])
    internal = hash_node(l0, l1)
    assert not MerkleTree.verify(internal, [(l1, "R")], tree.root)
    # Swapping proof sides fails.
    assert not MerkleTree.verify(l0, [(l1, "L")], tree.root)
