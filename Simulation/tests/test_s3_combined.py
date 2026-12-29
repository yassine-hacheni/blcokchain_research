import math

from src.scenarios.s3_combined import S3_POLICIES, build_specs, run_one

S3_CFG = {
    "duration_s": 80, "warmup_s": 5, "num_devices": 20, "lambda_global": 10,
    "seeds": [0], "compromise_time_range_s": [20, 25], "timestamp_window_s": 30,
    "policies": list(S3_POLICIES),
    "gateway_batch": {"batch_size": 20, "interval_s": 10},
    "ledger": {
        "profile": "normal", "median_s": 0.5, "sigma": 0.1,
        "failure_rate": 0.0, "max_retries": 2, "retry_delay_s": 0.1,
    },
    "attack": {"compromise_fraction": 0.05, "violation_prob": 0.4},
    "benign_violation_prob": 0.0,
    "reputation": {"alpha": 0.7, "tau": 0.6},
    "audit": {"period_s": 20},
}


def test_build_specs_policies():
    specs = build_specs(S3_CFG)
    assert {s["policy"] for s in specs} == set(S3_POLICIES)
    assert len(specs) == 3


def test_s3_policies_and_integrity():
    rows = {}
    for policy in S3_POLICIES:
        row = run_one(S3_CFG, {"policy": policy, "seed": 0})
        rows[policy] = row
        assert row["n_compromised_devices"] == 1
        assert row["n_submitted"] > 0
        assert row["integrity_ok"] == 1
        assert row["integrity_anomalies"] == 0
        # every pending record at revocation is resolved into exactly one outcome
        classified = (
            row["pending_anchored"] + row["pending_rejected"]
            + row["pending_marked"] + row["pending_failed_anchor"]
        )
        assert classified == row["pending_at_revocation"]
        assert row["compromise_to_revocation_median_s"] >= 0 if row["detected"] else True
        assert row["ledger_commit_latency_median_s"] >= 0
    # reject_pending rejects at least as many as other policies and anchors fewer
    assert rows["reject_pending"]["pending_rejected"] >= rows["anchor_all"]["pending_rejected"]
    assert rows["reject_pending"]["pending_anchored"] <= rows["anchor_all"]["pending_anchored"]
    assert rows["anchor_mark_revoked"]["pending_marked"] >= 0
    # anchor_mark_revoked marks records instead of leaving them unflagged
    assert (
        rows["anchor_mark_revoked"]["pending_marked"]
        + rows["anchor_mark_revoked"]["pending_anchored"]
        + rows["anchor_mark_revoked"]["pending_rejected"]
        + rows["anchor_mark_revoked"]["pending_failed_anchor"]
        == rows["anchor_mark_revoked"]["pending_at_revocation"]
    )
    assert rows["anchor_all"]["pending_anchored"] + rows["anchor_all"]["pending_failed_anchor"] \
        == rows["anchor_all"]["pending_at_revocation"]


def test_s3_delayed_ledger_commit_during_attack():
    cfg = dict(S3_CFG)
    cfg["ledger"] = {
        "profile": "normal", "median_s": 0.5, "sigma": 0.05, "failure_rate": 0.0,
        "max_retries": 2, "retry_delay_s": 0.1,
        "time_varying": [{"start_s": 0, "end_s": 80, "median_multiplier": 6.0}],
    }
    row = run_one(cfg, {"policy": "anchor_all", "seed": 0})
    assert row["ledger_commit_latency_median_s"] > 1.5
    assert row["pending_at_revocation"] >= 0
    assert row["integrity_ok"] == 1


def test_s3_determinism_same_seed():
    r1 = run_one(S3_CFG, {"policy": "reject_pending", "seed": 2})
    r2 = run_one(S3_CFG, {"policy": "reject_pending", "seed": 2})
    for k, v in r1.items():
        if k in ("audit_cpu_ms",):
            continue
        if isinstance(v, float) and math.isnan(v):
            assert isinstance(r2[k], float) and math.isnan(r2[k]), k
        else:
            assert r2[k] == v, k
