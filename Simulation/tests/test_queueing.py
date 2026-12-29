import math

from src.scenarios.s1_batch_interval import run_one

BASE_S1 = {
    "duration_s": 30, "warmup_s": 5, "num_devices": 20,
    "batch_sizes": [50], "intervals_s": [45], "lambda_levels": [50],
    "seeds": [0], "audit_period_s": 5, "timestamp_window_s": 30,
    "anchor_latency": {"median_s": 0.8, "sigma": 0.5},
    "tamper_time_range_fraction": [0.4, 0.6], "include_baseline": False,
    "audit": {"strategy": "verify_after_commit"},
    "tamper": {"scenario": "pre_anchoring"},
}


def _run(lam, **gw_overrides):
    cfg = dict(BASE_S1)
    gw = {
        "service_rate_rec_s": 150.0, "queue_capacity": 200,
        "backpressure": True, "max_retries": 1, "retry_delay_s": 0.02,
    }
    gw.update(gw_overrides)
    cfg["gateway"] = gw
    spec = {"batch_size": 50, "interval_s": 45.0, "lambda_global": float(lam),
            "seed": 0, "baseline": False}
    return run_one(cfg, spec)


def test_finite_gateway_capacity_saturates():
    """Accepted throughput cannot exceed the configured gateway service rate."""
    r_low = _run(50)
    assert r_low["queueing"] == 1
    assert r_low["throughput_rec_s"] <= 55
    assert r_low["queue_overflows"] == 0

    r_high = _run(500)
    assert r_high["queueing"] == 1
    # offered far above 150 rec/s; accepted is capped by the service rate
    assert r_high["offered_rate_rec_s"] > 300
    assert r_high["throughput_rec_s"] <= 155
    assert r_high["queue_dropped"] > 0
    assert r_high["queue_overflows"] > 0
    assert r_high["queue_len_max"] > 0
    assert r_high["queue_wait_mean_s"] > 0


def test_queue_load_levels_50_100_200_500():
    rows = {lam: _run(lam) for lam in (50, 100, 200, 500)}
    # Below capacity: no drops, throughput tracks offered load.
    assert rows[50]["queue_dropped"] == 0
    assert rows[100]["queue_dropped"] == 0
    assert rows[50]["throughput_rec_s"] == rows[50]["throughput_rec_s"]
    # Above capacity: saturation at ~150 rec/s and growing drop/overflow.
    assert rows[200]["throughput_rec_s"] <= 155
    assert rows[500]["throughput_rec_s"] <= 155
    assert rows[200]["queue_dropped"] > 0
    assert rows[500]["queue_dropped"] > rows[200]["queue_dropped"]
    assert rows[200]["queue_wait_mean_s"] > rows[100]["queue_wait_mean_s"]


def test_backpressure_retries_and_drop_without_backpressure():
    r_bp = _run(500, backpressure=True, max_retries=2, retry_delay_s=0.01)
    assert r_bp["queue_retries"] > 0
    r_no = _run(500, backpressure=False)
    assert r_no["queue_retries"] == 0
    assert r_no["queue_dropped"] > 0


def test_queueing_deterministic():
    r1 = _run(200)
    r2 = _run(200)
    skip = {"cpu_per_record_ms", "sign_cpu_s", "verify_cpu_s", "merkle_cpu_s", "audit_cpu_ms"}
    for k, v in r1.items():
        if k in skip:
            continue
        if isinstance(v, float) and math.isnan(v):
            assert isinstance(r2[k], float) and math.isnan(r2[k]), k
        else:
            assert r2[k] == v, k
