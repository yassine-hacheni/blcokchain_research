import math

import numpy as np
import pandas as pd

from analysis.analyze import cliffs_delta, describe, holm, paired_test
from src.adapters import FabricAdapter, LedgerAdapter, SimulatedAdapter
from src.core.ledger import SimulatedLedger


def test_simulated_adapter_submit_query_and_validation():
    adapter = SimulatedAdapter(ledger=SimulatedLedger(seed=1), seed=1,
                               default_median_s=0.2, default_sigma=0.1)
    assert isinstance(adapter, LedgerAdapter)
    assert adapter.mode == "simulated" and adapter.health()
    root = "ab" * 32
    res = adapter.submit_anchor(1, root, 5, 10.0, "gateway-0", "00" * 64)
    assert res.ok and res.committed and res.mode == "simulated"
    assert res.commit_latency_s is not None and res.commit_latency_s >= 0
    got = adapter.get_anchor(1)
    assert got is not None and got["root_hex"] == root and got["mode"] == "simulated"
    # duplicate sequence rejected
    dup = adapter.submit_anchor(1, root, 5, 11.0, "gateway-0")
    assert not dup.ok and "exists" in (dup.error or "")
    # invalid root rejected
    bad = adapter.submit_anchor(2, "zz" * 32, 5, 11.0, "gateway-0")
    assert not bad.ok
    short = adapter.submit_anchor(3, "ab" * 31, 5, 11.0, "gateway-0")
    assert not short.ok
    assert adapter.get_anchor(999) is None


def test_fabric_adapter_unavailable_does_not_fall_back_silently():
    adapter = FabricAdapter(base_url="http://127.0.0.1:9", timeout_s=0.5)
    assert adapter.mode == "fabric"
    assert adapter.health() is False
    res = adapter.submit_anchor(1, "ab" * 32, 2, 1.0, "gateway-0")
    assert not res.ok and not res.committed and res.mode == "fabric"
    assert res.error and "unavailable" in res.error
    assert adapter.get_anchor(1) is None


def test_analysis_statistics_helpers():
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    d = describe(vals)
    assert d["n"] == 5 and d["mean"] == 3.0
    assert d["median"] == 3.0
    assert d["std"] > 0
    assert d["ci95_low"] <= d["mean"] <= d["ci95_high"]
    assert math.isnan(describe([])["mean"])

    assert cliffs_delta(np.array([4.0, 5.0, 6.0]), np.array([1.0, 2.0, 3.0])) == 1.0
    assert cliffs_delta(np.array([1.0, 2.0]), np.array([1.0, 2.0])) == 0.0
    assert abs(cliffs_delta(np.array([3.0, 4.0, 5.0]), np.array([1.0, 2.0, 3.0])) - 8 / 9) < 1e-12

    a = pd.Series([10.0, 12.0, 14.0, 16.0, 18.0, 20.0], index=range(6))
    b = pd.Series([8.0, 10.0, 12.0, 14.0, 16.0, 18.0], index=range(6))
    t = paired_test(a, b, "metric")
    assert t["n"] == 6 and t["median_diff"] == 2.0
    assert t["effect_size_rank_biserial"] == 1.0
    assert -0.5 < t["effect_size_cliffs_delta"] < 0.5
    assert 0.0 <= t["p_value"] <= 1.0
    assert t["ci_low"] <= t["median_diff"] <= t["ci_high"]

    zero = paired_test(a, a, "metric")
    assert zero["all_zero"] and zero["median_diff"] == 0.0
    assert math.isnan(zero["p_value"])

    adj = holm([0.01, 0.04, 0.03])
    assert len(adj) == 3 and all(0.0 <= x <= 1.0 for x in adj)
    assert adj[0] >= 0.01
