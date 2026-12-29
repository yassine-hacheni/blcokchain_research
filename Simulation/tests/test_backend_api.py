import os
import tempfile
import time

import pytest

# Isolate API test artifacts before importing backend modules.
_TMP = tempfile.mkdtemp(prefix="trustchain_api_test_")
os.environ["TRUSTCHAIN_RESULTS_DIR"] = _TMP
os.environ["TRUSTCHAIN_DB"] = os.path.join(_TMP, "api", "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402

client = TestClient(app)


def _s1_config(**overrides):
    cfg = {
        "scenario": "s1",
        "duration_s": 12,
        "warmup_s": 1,
        "num_devices": 5,
        "lambda_levels": [20],
        "batch_sizes": [5],
        "intervals_s": [3],
        "seeds": [0],
        "timestamp_window_s": 30,
        "gateway": {"service_rate_rec_s": 100, "queue_capacity": 50, "backpressure": True},
        "ledger": {"profile": "normal", "median_s": 0.1, "sigma": 0.05},
        "audit": {"strategy": "hybrid", "period_s": 5},
        "tamper": {"scenario": "pre_anchoring", "fields": ["payload"]},
        "tamper_time_range_fraction": [0.4, 0.6],
        "include_baseline": False,
    }
    cfg.update(overrides)
    return cfg


def test_health_and_default_configs():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    for scenario in ("s1", "s2", "s3"):
        r = client.get(f"/api/configs/defaults/{scenario}")
        assert r.status_code == 200
        body = r.json()
        assert body["scenario"] == scenario
        assert isinstance(body["config"], dict)
    assert client.get("/api/configs/defaults/nope").status_code == 404


def test_config_validation_accepts_and_rejects():
    r = client.post("/api/configs/validate", json={"config": _s1_config()})
    assert r.status_code == 200 and r.json()["valid"] is True
    bad = _s1_config(warmup_s=12)
    r = client.post("/api/configs/validate", json={"config": bad})
    assert r.status_code == 422
    bad2 = _s1_config(audit={"strategy": "nonsense"})
    r = client.post("/api/configs/validate", json={"config": bad2})
    assert r.status_code == 422
    bad3 = _s1_config(ledger={"profile": "quantum"})
    assert client.post("/api/configs/validate", json={"config": bad3}).status_code == 422


def test_live_s1_session_lifecycle_and_events():
    cfg = _s1_config(duration_s=10)
    r = client.post("/api/live/sessions", json={"config": cfg, "autostart": False})
    assert r.status_code == 200
    snap = r.json()
    sid = snap["session_id"]
    assert snap["scenario"] == "s1" and snap["status"] == "paused"
    assert len(snap["devices"]) == 5

    client.post(f"/api/live/sessions/{sid}/speed", json={"speed": 10000})
    r = client.post(f"/api/live/sessions/{sid}/pause")
    assert r.json()["paused"] is True
    r = client.post(f"/api/live/sessions/{sid}/step", json={"n": 5})
    assert r.status_code == 200

    client.post(f"/api/live/sessions/{sid}/resume")
    # Wait until the short simulation finishes.
    deadline = time.time() + 15
    while time.time() < deadline:
        snap = client.get(f"/api/live/sessions/{sid}").json()
        if snap["status"] == "finished":
            break
        time.sleep(0.1)
    assert snap["status"] == "finished"
    assert snap["stats"]["offered"] > 0
    assert snap["stats"]["accepted"] > 0
    assert len(snap["batches"]) > 0
    assert snap["event_count"] > 0
    ev = client.get(f"/api/live/sessions/{sid}/events", params={"after": -1, "limit": 10}).json()
    assert len(ev["events"]) > 0 and ev["last_index"] >= 0
    ts = client.get(f"/api/live/sessions/{sid}/timeseries").json()
    assert "queue" in ts and "throughput" in ts
    recs = client.get(f"/api/live/sessions/{sid}/records", params={"limit": 5}).json()
    assert recs["total"] > 0
    leaf = recs["records"][0]["leaf"]
    one = client.get(f"/api/live/sessions/{sid}/records/{leaf}").json()
    assert one["leaf"] == leaf
    seq = snap["batches"][0]["seq"]
    assert client.get(f"/api/live/sessions/{sid}/batches/{seq}").json()["seq"] == seq
    assert client.get(f"/api/live/sessions/{sid}/devices/device-000").status_code == 200
    # SSE stream on a finished session yields at least the snapshot event and terminates.
    with client.stream("GET", f"/api/live/sessions/{sid}/stream", params={"after": 0}) as resp:
        assert resp.status_code == 200
        text = "".join(resp.iter_text())
    assert "event: snapshot" in text
    # reset restarts a fresh session
    r = client.post(f"/api/live/sessions/{sid}/reset")
    assert r.status_code == 200
    assert r.json()["session_id"] == sid
    assert client.delete(f"/api/live/sessions/{sid}").json()["deleted"] is True
    assert client.get(f"/api/live/sessions/{sid}").status_code == 404


def test_live_s2_and_s3_sessions_run():
    s2 = {
        "scenario": "s2", "duration_s": 30, "warmup_s": 1, "num_devices": 5,
        "lambda_global": 5, "seeds": [0], "seed": 0, "compromise_time_range_s": [5, 8],
        "timestamp_window_s": 30, "batch_size": 5, "interval_s": 5,
        "strategy": "reputation", "method": "ewma", "alpha": 0.8, "tau": 0.6,
        "gateway_batch": {"batch_size": 5, "interval_s": 5},
        "ledger": {"profile": "normal", "median_s": 0.05, "sigma": 0.02},
        "reputation": {"methods": ["ewma"], "alphas": [0.8], "taus": [0.6],
                       "sliding_window_size": 10, "tau_modes": ["fixed"],
                       "severity_weights": {"timestamp": 1, "counter_gap": 1, "policy": 1,
                                            "burst": 1, "replay": 0.5, "signature": 1}},
        "subscenarios": {"s2a": {"violation_prob": 0.4, "benign_violation_prob": 0.0,
                                  "compromised": True}},
        "audit": {"period_s": 10},
    }
    r = client.post("/api/live/sessions", json={"config": s2, "autostart": True})
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    client.post(f"/api/live/sessions/{sid}/speed", json={"speed": 10000})
    deadline = time.time() + 15
    while time.time() < deadline:
        snap = client.get(f"/api/live/sessions/{sid}").json()
        if snap["status"] in ("finished", "error"):
            break
        time.sleep(0.1)
    assert snap["status"] == "finished", snap
    assert snap["stats"]["offered"] > 0
    client.delete(f"/api/live/sessions/{sid}")

    s3 = _s1_config(scenario="s3", duration_s=30, batch_size=5, interval_s=5,
                    policy="reject_pending", attack={"compromise_fraction": 0.2,
                                                     "violation_prob": 0.4},
                    benign_violation_prob=0.0,
                    reputation={"alpha": 0.8, "tau": 0.6})
    r = client.post("/api/live/sessions", json={"config": s3, "autostart": True})
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    client.post(f"/api/live/sessions/{sid}/speed", json={"speed": 10000})
    deadline = time.time() + 15
    while time.time() < deadline:
        snap = client.get(f"/api/live/sessions/{sid}").json()
        if snap["status"] in ("finished", "error"):
            break
        time.sleep(0.1)
    assert snap["status"] == "finished", snap
    assert snap["policy"] == "reject_pending"
    client.delete(f"/api/live/sessions/{sid}")


def test_batch_run_end_to_end_and_dashboard_from_raw_csv():
    cfg = _s1_config()
    r = client.post("/api/runs", json={"config": cfg, "jobs": 1})
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    deadline = time.time() + 30
    run = None
    while time.time() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("completed", "failed"):
            break
        time.sleep(0.2)
    assert run and run["status"] == "completed", run
    res = client.get(f"/api/runs/{run_id}/results").json()
    assert len(res["rows"]) == 1
    assert res["rows"][0]["scenario"] == "s1"
    assert "throughput_rec_s" in res["columns"]
    # reproducibility artifacts exist
    runs_dir = os.path.dirname(run["results_csv"])
    assert os.path.exists(os.path.join(runs_dir, "config.yaml"))
    assert os.path.exists(os.path.join(runs_dir, "metadata.json"))
    # export
    csv_r = client.get(f"/api/runs/{run_id}/export", params={"format": "csv"})
    assert csv_r.status_code == 200 and b"throughput_rec_s" in csv_r.content
    json_r = client.get(f"/api/runs/{run_id}/export", params={"format": "json"})
    assert json_r.status_code == 200 and isinstance(json_r.json(), list)
    # runs list and delete
    ids = [x["id"] for x in client.get("/api/runs").json()["runs"]]
    assert run_id in ids
    assert client.delete(f"/api/runs/{run_id}").json()["deleted"] is True

    # Results API reads the raw CSV written by the subprocess as an experiment.
    exp_name = os.path.basename(runs_dir)
    from backend import results as results_mod
    original = results_mod.RESULTS_DIR
    from pathlib import Path
    results_mod.RESULTS_DIR = Path(_TMP) / "api" / "runs"
    try:
        exps = client.get("/api/experiments").json()["experiments"]
        assert any(e["experiment"] == exp_name for e in exps)
        rows = client.get(f"/api/experiments/{exp_name}/rows").json()
        assert rows["total"] == 1
        summ = client.get(f"/api/experiments/{exp_name}/summary").json()
        assert summ["total_rows"] == 1
        assert "throughput_rec_s" in summ["metrics"]
        assert "mean" in summ["metrics"]["throughput_rec_s"]
        export = client.get(f"/api/experiments/{exp_name}/export", params={"format": "json"})
        assert export.status_code == 200 and len(export.json()) == 1
        comp = client.post("/api/compare", json={"specs": [
            {"experiment": exp_name},
            {"experiment": exp_name, "seed": 0},
        ]}).json()
        assert len(comp["comparisons"]) == 2
    finally:
        results_mod.RESULTS_DIR = original


def test_live_empty_session_list_and_unknown_ids():
    assert "sessions" in client.get("/api/live/sessions").json()
    assert client.get("/api/live/sessions/doesnotexist").status_code == 404
    assert client.post("/api/live/sessions/doesnotexist/pause").status_code == 404
    assert client.delete("/api/live/sessions/doesnotexist").status_code == 404
    assert client.get("/api/runs/doesnotexist").status_code == 404
