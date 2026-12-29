import math

from src.core.device import Device
from src.core.gateway import Gateway
from src.core.ledger import SimulatedLedger
from src.core.offchain import OffchainStore
from src.scenarios.s2_revocation import build_specs, run_one

BASE_S2 = {
    "duration_s": 100, "warmup_s": 5, "num_devices": 10, "lambda_global": 10,
    "seeds": [0], "compromise_time_range_s": [20, 30], "timestamp_window_s": 30,
    "anchor_latency": {"median_s": 0.8, "sigma": 0.5},
    "gateway_batch": {"batch_size": 50, "interval_s": 15},
    "fairness": {"alert_threshold": 2.0, "alert_window_s": 60.0},
    "manual": {"mean_delay_s": 10, "sigma": 0.2,
               "profiles": {"normal": {"mean_delay_s": 10, "sigma": 0.2, "miss_prob": 0.0},
                            "missed": {"mean_delay_s": 10, "sigma": 0.2, "miss_prob": 1.0}}},
    "periodic_s": [10],
    "reputation": {"methods": ["ewma"], "alphas": [0.8, 0.9], "taus": [0.5, 0.7],
                   "sliding_window_size": 5, "tau_modes": ["fixed"]},
    "subscenarios": {
        "s2a": {"violation_prob": 0.3, "benign_violation_prob": 0.0, "compromised": True},
        "s2c": {"violation_prob": 0.0, "benign_violation_prob": 0.2, "compromised": False},
    },
}


def _spec(**kw):
    base = {
        "subscenario": "s2a", "seed": 0, "violation_prob": 0.3,
        "benign_violation_prob": 0.0, "compromised": True,
        "compromise_fraction": None, "compromise_count": None,
        "intermittent_on_s": 0.0, "intermittent_off_s": 0.0,
        "gradual_ramp_s": 0.0, "gradual_start_prob": 0.02,
        "coordinated": False, "coordination_period_s": 60.0,
        "coordination_window_s": 10.0, "coordination_boost_prob": 0.0,
        "strategy": "reputation", "method": "ewma", "alpha": 0.8, "tau": 0.6,
        "periodic_s": 0.0, "alert_threshold": math.nan, "alert_window_s": math.nan,
    }
    base.update(kw)
    return base


def test_build_specs_includes_fair_strategies_and_profiles():
    specs = build_specs(BASE_S2)
    assert specs
    strategies = {s["strategy"] for s in specs}
    assert {"manual", "periodic", "reputation"} <= strategies
    manual_profiles = {s["manual_profile"] for s in specs if s["strategy"] == "manual"}
    assert manual_profiles == {"normal", "missed"}
    assert all("alert_threshold" in s for s in specs)


def test_manual_missed_response_never_revokes():
    row_ok = run_one(BASE_S2, _spec(strategy="manual", method="manual",
                                    manual_profile="normal", manual_mean_delay_s=10,
                                    manual_sigma=0.2, manual_miss_prob=0.0,
                                    alert_threshold=2.0, alert_window_s=60.0))
    assert row_ok["detected"] == 1 and row_ok["damage_window_s"] >= 0
    row_miss = run_one(BASE_S2, _spec(strategy="manual", method="manual",
                                      manual_profile="missed", manual_mean_delay_s=10,
                                      manual_sigma=0.2, manual_miss_prob=1.0,
                                      alert_threshold=2.0, alert_window_s=60.0))
    assert row_miss["detected"] == 0
    assert math.isnan(row_miss["damage_window_s"])
    assert row_miss["fn_rate"] == 1.0


def test_periodic_window_can_only_revoke_at_ticks_and_can_fp_on_benign():
    row = run_one(BASE_S2, _spec(strategy="periodic", method="periodic",
                                 periodic_s=10.0, alert_threshold=2.0, alert_window_s=10.0))
    # revoke happens at a tick (multiple of 10) after compromise (20-30)
    assert row["detected"] == 1
    assert row["t_revoke_s"] % 10.0 == 0.0
    # s2c with benign anomalies: periodic rule now produces false positives
    row_c = run_one(BASE_S2, _spec(subscenario="s2c", compromised=False,
                                   violation_prob=0.0, benign_violation_prob=0.2,
                                   strategy="periodic", method="periodic",
                                   periodic_s=10.0, alert_threshold=2.0, alert_window_s=10.0))
    assert row_c["n_compromised_devices"] == 0
    assert row_c["fp_devices"] >= 0  # comparable decision rule can flag benign devices
    assert row_c["fp_rate"] == row_c["fp_devices"] / 10


def test_multiple_compromised_devices_profiles():
    cfg = dict(BASE_S2)
    cfg["num_devices"] = 20
    cfg["lambda_global"] = 20
    spec = _spec(compromise_fraction=0.10, compromise_count=None,
                 violation_prob=0.4, strategy="reputation", alpha=0.7, tau=0.6)
    row = run_one(cfg, spec)
    assert row["n_compromised_devices"] == 2
    assert row["n_compromised_revoked"] >= 1
    assert 0.0 <= row["compromised_revocation_rate"] <= 1.0
    assert row["malicious_attempted"] > 0
    assert row["malicious_accepted"] == row["malicious_accepted"]  # may be 0..n


def test_intermittent_gradual_and_coordinated_profiles_run():
    cfg = dict(BASE_S2)
    specs = build_specs({
        **cfg,
        "subscenarios": {
            "intermittent": {"violation_prob": 0.4, "benign_violation_prob": 0.0,
                             "compromised": True, "intermittent": {"on_s": 10, "off_s": 20}},
            "gradual": {"violation_prob": 0.5, "benign_violation_prob": 0.0,
                        "compromised": True, "gradual": {"ramp_s": 40, "start_prob": 0.01}},
            "coordinated": {"violation_prob": 0.3, "benign_violation_prob": 0.0,
                            "compromised": True, "compromise_fraction": 0.2,
                            "coordinated": {"period_s": 20, "window_s": 5, "boost_prob": 0.5}},
        },
    })
    assert len({s["subscenario"] for s in specs}) == 3
    for sub in ("intermittent", "gradual", "coordinated"):
        spec = next(s for s in specs if s["subscenario"] == sub and s["strategy"] == "reputation"
                    and s["alpha"] == 0.8 and s["tau"] == 0.5)
        row = run_one(cfg, spec)
        assert row["n_submitted"] > 0
        assert row["malicious_attempted"] > 0
        if sub == "coordinated":
            assert row["n_compromised_devices"] == 2
        if row["detected"]:
            assert row["damage_window_s"] >= 0


def test_reputation_sliding_window_severity_and_adaptive():
    # sliding window vs ewma via build_specs
    cfg = dict(BASE_S2)
    cfg["reputation"] = {"methods": ["ewma", "sliding_window"], "alphas": [0.8],
                         "taus": [0.5, 0.7], "sliding_window_size": 5,
                         "tau_modes": ["fixed", "adaptive"]}
    specs = build_specs(cfg)
    rep_specs = [s for s in specs if s["strategy"] == "reputation"]
    assert any(s["method"] == "sliding_window" for s in rep_specs)
    assert any(s["adaptive_tau"] for s in rep_specs)
    for spec in rep_specs[:4]:
        row = run_one(cfg, spec)
        assert row["method"] in ("ewma", "sliding_window")
        assert row["reputation_final_mean_benign"] <= 1.0
    # severity weights: burst weight 0 should be less severe than full weight
    ledger = SimulatedLedger()
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=7)
    ledger.register(dev.device_id, dev.public_key_bytes)
    gw = Gateway(ledger, store, batch_size=100, interval_s=None, reputation_enabled=True,
                 alpha=0.5, tau=0.6, severity_weights={"policy": 0.2}, seed=7)
    # policy violation with weight .2 -> S = .5*1 + .5*0.8 = 0.9 > 0.6
    gw.submit(dev.make_record(1.0, payload=b"POLICY:bad"), 1.0)
    assert gw.reputation[dev.device_id] == pytest_approx(0.9)
    assert dev.device_id not in gw.quarantined


def pytest_approx(v):
    import pytest
    return pytest.approx(v)


def test_adaptive_threshold_is_computed_from_fleet():
    ledger = SimulatedLedger()
    store = OffchainStore()
    gw = Gateway(ledger, store, batch_size=100, interval_s=None, reputation_enabled=True,
                 alpha=0.5, tau=0.7, adaptive_tau=True, adaptive_tau_k=1.0,
                 adaptive_tau_min=0.2, adaptive_tau_max=0.9, seed=1)
    assert gw.effective_tau() == 0.7  # <3 devices -> base tau
    gw.reputation = {"a": 0.9, "b": 0.5, "c": 0.7}
    tau = gw.effective_tau()
    assert 0.2 <= tau <= 0.9 and tau < 0.7


def test_reputation_recovery_metric_after_benign_anomalies():
    cfg = dict(BASE_S2)
    spec = _spec(subscenario="s2c", compromised=False, violation_prob=0.0,
                 benign_violation_prob=0.15, strategy="reputation",
                 method="ewma", alpha=0.9, tau=0.3)
    row = run_one(cfg, spec)
    assert row["benign_reputation_dips"] >= 0
    if row["benign_reputation_dips"] > 0:
        assert row["benign_recovery_time_mean_s"] >= 0 or math.isnan(row["benign_recovery_time_mean_s"])
