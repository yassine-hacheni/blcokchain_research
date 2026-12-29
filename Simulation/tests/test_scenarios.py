import math

from src.attacks.injector import AttackInjector
from src.core.offchain import OffchainStore
from src.core.device import Device

S1_CFG = {
    "duration_s": 30, "warmup_s": 5, "num_devices": 5,
    "batch_sizes": [10, 50], "intervals_s": [5, 30], "lambda_levels": [20],
    "seeds": [0], "audit_period_s": 2, "timestamp_window_s": 30,
    "anchor_latency": {"median_s": 0.8, "sigma": 0.5},
    "tamper_time_range_fraction": [0.3, 0.5], "include_baseline": True,
}

S2_CFG = {
    "duration_s": 120, "warmup_s": 5, "num_devices": 10, "lambda_global": 20,
    "seeds": [0], "compromise_time_range_s": [20, 40], "timestamp_window_s": 30,
    "anchor_latency": {"median_s": 0.8, "sigma": 0.5},
    "gateway_batch": {"batch_size": 50, "interval_s": 15},
    "manual": {"mean_delay_s": 30, "sigma": 0.5},
    "periodic_s": [10], "reputation": {"alphas": [0.9], "taus": [0.7]},
    "subscenarios": {
        "s2a": {"violation_prob": 0.3, "benign_violation_prob": 0.01, "compromised": True},
        "s2c": {"violation_prob": 0.0, "benign_violation_prob": 0.03, "compromised": False},
    },
}


def test_s1_tiny_run_detects_tamper_and_baseline_does_not():
    from src.scenarios.s1_batch_interval import run_one

    row = run_one(S1_CFG, {"batch_size": 1, "interval_s": 1.0, "lambda_global": 20,
                           "seed": 0, "baseline": False})
    assert row["n_accepted_post_warmup"] > 0
    assert row["n_anchors"] > 0
    assert row["detected"] == 1
    assert row["detection_delay_s"] >= 0

    base = run_one(S1_CFG, {"batch_size": 0, "interval_s": 0.0, "lambda_global": 20,
                            "seed": 0, "baseline": True})
    assert base["detected"] == 0 and math.isnan(base["detection_delay_s"])


def test_determinism_same_seed_same_deterministic_metrics():
    from src.scenarios.s1_batch_interval import run_one

    spec = {"batch_size": 10, "interval_s": 5.0, "lambda_global": 20,
            "seed": 3, "baseline": False}
    r1 = run_one(S1_CFG, spec)
    r2 = run_one(S1_CFG, spec)
    # CPU columns are real wall-clock measurements: excluded by design.
    skip = {"cpu_per_record_ms", "sign_cpu_s", "verify_cpu_s", "merkle_cpu_s", "audit_cpu_ms"}
    for k, v in r1.items():
        if k in skip:
            continue
        if isinstance(v, float) and math.isnan(v):
            assert isinstance(r2[k], float) and math.isnan(r2[k]), k
        else:
            assert r2[k] == v, k


def test_s2_tiny_runs():
    from src.scenarios.s2_revocation import build_specs, run_one

    specs = build_specs(S2_CFG)
    assert specs, "expected specs"
    for spec in specs[:6]:
        row = run_one(S2_CFG, spec)
        assert row["n_submitted"] > 0
        assert 0.0 <= row["fp_rate"] <= 1.0
        if row["detected"]:
            assert row["damage_window_s"] >= 0
        else:
            assert math.isnan(row["damage_window_s"])


def test_ground_truth_labels_independent_of_gateway():
    """Injector labels exist before/without any gateway decision."""
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=1)
    rec = dev.make_record(1.0)
    store.put(rec)
    injector = AttackInjector(seed=1)
    ev = injector.tamper_random_record(store, sim_time=5.0)
    assert ev.kind == "tamper" and ev.leaf_hex == rec.leaf.hex()
    assert ev.timestamp == 5.0
    # Label recorded even though no gateway/auditor was involved at all.
    assert injector.tamper_events() == [ev]
    # And malicious labels are recorded at emission time, before submission.
    injector.record_malicious(dev.device_id, 6.0, "policy")
    assert injector.malicious_labels()[0].detail == "policy"
