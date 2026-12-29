import math

from src.attacks.injector import AttackInjector
from src.core.auditor import Auditor
from src.core.device import Device
from src.core.ledger import SimulatedLedger
from src.core.offchain import OffchainStore
from src.scenarios.s1_batch_interval import run_one

S1_CFG = {
    "duration_s": 40, "warmup_s": 5, "num_devices": 10,
    "batch_sizes": [10], "intervals_s": [5], "lambda_levels": [20],
    "seeds": [0], "timestamp_window_s": 30,
    "audit": {"strategy": "hybrid", "period_s": 3, "sample_fraction": 1.0,
              "on_demand_times_s": [30.0]},
    "ledger": {"profile": "normal", "median_s": 0.2, "sigma": 0.1},
    "tamper": {"scenario": "pre_anchoring", "fields": ["payload", "timestamp", "counter"],
               "n_records": 3, "n_events": 3},
    "tamper_time_range_fraction": [0.4, 0.6], "include_baseline": False,
}


def _run(cfg, **spec_extra):
    spec = {"batch_size": 10, "interval_s": 5.0, "lambda_global": 20,
            "seed": 0, "baseline": False, **spec_extra}
    return run_one(cfg, spec)


def test_selective_field_tamper_changes_recomputed_leaf():
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=1)
    rec = dev.make_record(1.0, payload=b"sensor:1")
    store.put(rec)
    injector = AttackInjector(seed=1)
    for field in ("payload", "timestamp", "counter", "salt", "device_id"):
        # restore original before each field test
        store.put(rec)
        ev = injector.tamper_leaf(store, rec.leaf, 2.0, field=field)
        assert ev is not None
        assert store.recomputed_leaf(rec.leaf) != rec.leaf, field


def test_all_tamper_scenarios_detected_with_hybrid_audit():
    for scenario in ("pre_anchoring", "historical", "multiple", "selective", "repeated"):
        cfg = dict(S1_CFG)
        cfg["audit"] = dict(S1_CFG["audit"], strategy="hybrid")
        cfg["tamper"] = dict(S1_CFG["tamper"], scenario=scenario)
        row = _run(cfg)
        assert row["tamper_scenario"] == scenario
        assert row["n_tamper_events"] >= 1
        assert row["n_ground_truth_tamper_labels"] == row["n_tamper_events"]
        assert row["detected"] == 1, scenario
        assert row["detection_delay_s"] >= 0
    # multiple tampering affects several records
    cfg_m = dict(S1_CFG)
    cfg_m["tamper"] = dict(S1_CFG["tamper"], scenario="multiple", n_records=3)
    row_m = _run(cfg_m)
    assert row_m["n_tampered_records"] == 3
    # repeated tampering injects several events at different times
    cfg_r = dict(S1_CFG)
    cfg_r["tamper"] = dict(S1_CFG["tamper"], scenario="repeated", n_events=4)
    row_r = _run(cfg_r)
    assert row_r["n_tamper_events"] == 4


def test_audit_strategies_behave_as_expected():
    rows = {}
    for strat in ("verify_after_commit", "periodic_full", "random_sampling", "on_demand", "hybrid"):
        cfg = dict(S1_CFG)
        cfg["audit"] = dict(S1_CFG["audit"], strategy=strat)
        cfg["tamper"] = dict(S1_CFG["tamper"], scenario="pre_anchoring")
        rows[strat] = _run(cfg, audit_strategy=strat)
    # verify_after_commit and hybrid detect pre-anchoring tampering at commit
    assert rows["verify_after_commit"]["detected"] == 1
    assert rows["hybrid"]["detected"] == 1
    # periodic full audit detects at next tick (polling delay)
    assert rows["periodic_full"]["detected"] == 1
    # on-demand at t=30 detects the pre-anchoring tamper
    assert rows["on_demand"]["detected"] == 1
    assert rows["on_demand"]["detection_time_s"] == 30.0
    assert rows["on_demand"]["audit_n_runs"] >= 1
    # random sampling with fraction 1.0 checks proofs and detects
    assert rows["random_sampling"]["detected"] == 1
    assert rows["random_sampling"]["audit_proofs_checked"] > 0
    # audit metrics are populated
    assert rows["hybrid"]["audit_records_checked"] > 0
    assert rows["hybrid"]["audit_workload_records_per_s"] > 0
    assert rows["hybrid"]["audit_cpu_ms"] >= 0


def test_verify_after_commit_misses_historical_tamper_but_periodic_catches_it():
    cfg = dict(S1_CFG)
    cfg["tamper"] = dict(S1_CFG["tamper"], scenario="historical", fields=["payload"])
    cfg["tamper_time_range_fraction"] = [0.6, 0.8]
    cfg["audit"] = dict(S1_CFG["audit"], strategy="verify_after_commit")
    row_vac = _run(cfg, audit_strategy="verify_after_commit")
    assert row_vac["detected"] == 0
    cfg2 = dict(cfg)
    cfg2["audit"] = dict(S1_CFG["audit"], strategy="periodic_full")
    row_per = _run(cfg2, audit_strategy="periodic_full")
    assert row_per["detected"] == 1
    assert row_per["detection_delay_s"] >= 0


def test_auditor_rechecks_anchor_and_counts_workload():
    ledger = SimulatedLedger()
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=3)
    ledger.register(dev.device_id, dev.public_key_bytes)
    recs = [dev.make_record(float(i + 1)) for i in range(4)]
    for i, r in enumerate(recs, start=1):
        store.put(r)
    gw = __import__("src.core.gateway", fromlist=["Gateway"]).Gateway(
        ledger, store, batch_size=10, interval_s=None, seed=3,
        anchor_median_s=0.1, anchor_sigma=0.01,
    )
    for i, r in enumerate(recs, start=1):
        assert gw.submit(r, float(i)).accepted
    anchor = gw.flush(10.0)
    auditor = Auditor(ledger, store)
    out1 = auditor.audit_full([anchor])
    assert not out1.detected and out1.records_checked == 4
    # tamper AFTER first audit: full audit must re-check, not skip reported anchors
    store.tamper(recs[1].leaf, b"TAMPERED")
    out2 = auditor.audit_full([anchor])
    assert out2.detected and out2.batch_seq == anchor.seq
    # sampling catches the tampered record when it is sampled
    assert auditor.verify_inclusion(recs[0].leaf, anchor)
    assert not auditor.verify_inclusion(recs[1].leaf, anchor)
    assert auditor.total_records_checked == 8
