import math

import numpy as np
import pytest

from src.core.device import Device
from src.core.gateway import Gateway
from src.core.ledger import LedgerConditions, SimulatedLedger
from src.core.offchain import OffchainStore


def test_profiles_latency_ordering():
    medians = {}
    for profile in ("fast", "normal", "slow", "congested"):
        cond = LedgerConditions.from_config({"profile": profile})
        ledger = SimulatedLedger(conditions=cond, seed=1)
        # median of many samples approximates profile median
        samples = [ledger.schedule_commit(0.0).committed_at for _ in range(400)]
        medians[profile] = float(np.median(samples))
    assert medians["fast"] < medians["normal"] < medians["slow"] < medians["congested"]


def test_failures_and_retries_tracked():
    cond = LedgerConditions.from_config({
        "profile": "normal", "failure_rate": 1.0, "max_retries": 2,
        "retry_delay_s": 0.5,
    })
    ledger = SimulatedLedger(conditions=cond, seed=2)
    sched = ledger.schedule_commit(0.0)
    assert not sched.committed
    assert sched.attempts == 3  # initial + max_retries
    assert sched.failed_attempts == 3
    assert sched.committed_at is None

    cond2 = LedgerConditions.from_config({
        "profile": "normal", "failure_rate": 0.5, "max_retries": 20,
        "retry_delay_s": 0.1,
    })
    ledger2 = SimulatedLedger(conditions=cond2, seed=2)
    s = ledger2.schedule_commit(0.0)
    assert s.committed and s.attempts >= 1
    assert s.committed_at > 0


def test_unavailable_window_shifts_commit():
    cond = LedgerConditions.from_config({
        "profile": "fast", "median_s": 0.1, "sigma": 0.01,
        "unavailable_windows": [[5.0, 20.0]],
    })
    ledger = SimulatedLedger(conditions=cond, seed=3)
    s = ledger.schedule_commit(10.0)
    assert s.committed
    assert s.unavailable_wait_s >= 9.9
    assert s.committed_at >= 20.0


def test_time_varying_latency_multiplier():
    cond = LedgerConditions.from_config({
        "profile": "normal", "median_s": 1.0, "sigma": 0.01,
        "time_varying": [{"start_s": 100.0, "end_s": 200.0, "median_multiplier": 10.0}],
    })
    ledger = SimulatedLedger(conditions=cond, seed=4)
    before = [ledger.schedule_commit(10.0).committed_at - 10.0 for _ in range(50)]
    during = [ledger.schedule_commit(150.0).committed_at - 150.0 for _ in range(50)]
    assert np.median(during) > 8 * np.median(before)


def test_gateway_records_failed_anchor_and_retry_metrics():
    cond = LedgerConditions.from_config({
        "profile": "normal", "median_s": 0.5, "sigma": 0.1,
        "failure_rate": 1.0, "max_retries": 1, "retry_delay_s": 0.2,
    })
    ledger = SimulatedLedger(conditions=cond, seed=5)
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=5)
    ledger.register(dev.device_id, dev.public_key_bytes)
    gw = Gateway(ledger, store, batch_size=10, interval_s=None, seed=5)
    rec = dev.make_record(1.0)
    assert gw.submit(rec, 1.0).accepted
    anchor = gw.flush(2.0)
    assert anchor is not None and not anchor.committed
    assert anchor.attempts == 2 and anchor.failed_attempts == 2
    assert ledger.stats["tx_failed"] == 1
    assert ledger.anchors_committed_at(10_000.0) == []


def test_time_varying_window_affects_s1_run():
    from src.scenarios.s1_batch_interval import run_one

    cfg = {
        "duration_s": 30, "warmup_s": 5, "num_devices": 10,
        "batch_sizes": [20], "intervals_s": [5], "lambda_levels": [20],
        "seeds": [0], "timestamp_window_s": 30,
        "audit": {"strategy": "verify_after_commit"},
        "tamper": {"scenario": "pre_anchoring"},
        "tamper_time_range_fraction": [0.4, 0.6], "include_baseline": False,
        "ledger": {
            "profile": "normal", "median_s": 0.5, "sigma": 0.1,
            "time_varying": [{"start_s": 0, "end_s": 30, "median_multiplier": 5.0}],
        },
    }
    row = run_one(cfg, {"batch_size": 20, "interval_s": 5.0, "lambda_global": 20,
                        "seed": 0, "baseline": False})
    assert row["n_anchors"] > 0
    assert row["anchor_latency_p50_s"] > 1.5
