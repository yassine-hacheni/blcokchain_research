"""Tests for the separate real-Fabric prototype bridge (no Docker required)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def _load_service():
    path = ROOT / "fabric" / "service" / "app.py"
    spec = importlib.util.spec_from_file_location("fabric_service_app", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_fabric_service_health_and_validation(monkeypatch, tmp_path):
    svc = _load_service()
    client = TestClient(svc.app)

    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "real_fabric_prototype"
    assert "not" not in body["note"].lower() or "simulated" not in body["note"].lower()

    # Invalid payloads are rejected before launching any subprocess.
    bad = client.post("/anchor", json={
        "seq": 0, "root_hex": "zz", "n_records": 0,
        "sealed_at": "", "gateway_id": "",
    })
    assert bad.status_code == 422

    # Missing CLI / Fabric network maps to 503, not a silent simulated fallback.
    monkeypatch.setenv("FABRIC_CLIENT_DIR", str(tmp_path))
    r = client.post("/anchor", json={
        "seq": 1, "root_hex": "ab" * 32, "n_records": 2,
        "sealed_at": "2026-01-01T00:00:00Z", "gateway_id": "gw-0",
    })
    assert r.status_code == 503
    assert r.json()["detail"]["kind"] == "unavailable"

    r = client.get("/anchor/abc")
    assert r.status_code == 422
    r = client.get("/anchor/0")
    assert r.status_code == 422
