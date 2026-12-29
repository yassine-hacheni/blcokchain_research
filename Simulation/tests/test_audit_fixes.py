"""Regression tests for the defects found in the December 2026 audit."""
import math
from pathlib import Path

import yaml

from src.core.device import Device
from src.core.gateway import Gateway
from src.core.ledger import SimulatedLedger
from src.core.offchain import OffchainStore
from src.scenarios import s2_revocation, s3_combined

CONFIGS = Path(__file__).resolve().parent.parent / "configs"


def _load(name):
    return yaml.safe_load((CONFIGS / name).read_text(encoding="utf-8"))


def test_one_violation_in_first_record_does_not_revoke():
    for method in ("ewma", "sliding_window"):
        ledger = SimulatedLedger()
        dev = Device.from_seed("d", 0)
        ledger.register("d", dev.public_key_bytes)
        gw = Gateway(ledger, OffchainStore(), reputation_enabled=True, alpha=0.9,
                     tau=0.6, reputation_method=method)
        gw.submit(dev.make_record(0.0, timestamp_offset=-40), 0.0)
        assert not gw.quarantined, method


def test_revocation_before_compromise_is_a_false_positive():
    cfg = _load("s2_reputation.yaml")
    specs = [s for s in s2_revocation.build_specs(cfg)
             if s["subscenario"] == "s2a" and s.get("adaptive_tau") and s["method"] == "ewma"]
    early = 0
    for spec in specs[:12]:
        row = s2_revocation.run_one({**cfg, "duration_s": 240}, spec)
        assert math.isnan(row["damage_window_s"]) or row["damage_window_s"] >= 0
        if row["n_revoked_before_compromise"]:
            early += 1
            assert math.isnan(row["detected"]) and row["fp_devices"] >= 1
    assert early >= 1  # the case really occurs in these seeds


def test_adaptive_mode_is_not_duplicated_per_tau():
    specs = s2_revocation.build_specs(_load("s2_reputation.yaml"))
    adaptive = [(s["subscenario"], s["method"], s["seed"]) for s in specs if s.get("adaptive_tau")]
    assert len(adaptive) == len(set(adaptive))


def test_s3_reports_ledger_retries():
    cfg = _load("s3_combined.yaml")
    assert "scenario" in cfg and not any("make backend" in str(k) for k in cfg)
    row = s3_combined.run_one(cfg, {"policy": "anchor_all", "seed": 0})
    assert row["ledger_tx_retries"] > 0
