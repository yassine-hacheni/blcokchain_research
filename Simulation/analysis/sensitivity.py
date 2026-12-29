"""Sensitivity analysis over simulated ledger conditions.

Runs S1 (anchoring) and optionally S3 (combined revocation policies) under the
four simulated ledger profiles (fast / normal / slow / congested) and writes
raw rows to results/sensitivity/runs.csv plus a summary table.

Example (illustrative quick run, 3 seeds):
    python analysis/sensitivity.py --seeds 3 --jobs 8
Full run:
    python analysis/sensitivity.py --seeds 30 --jobs 8

Only the simulated ledger model in src/core/ledger.py is exercised; these are
not measurements from a real Hyperledger Fabric network.
"""
from __future__ import annotations

import argparse
import copy
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# Failure rates come from the profile itself (src/core/ledger.py LEDGER_PROFILES).
S1_BATCH_SIZES = (1, 10, 50, 100)


def _worker(task: dict) -> dict:
    kind = task["kind"]
    if kind == "s1":
        from src.scenarios import s1_batch_interval as mod
    else:
        from src.scenarios import s3_combined as mod
    row = mod.run_one(task["cfg"], task["spec"])
    row["sensitivity_family"] = kind
    row["ledger_profile"] = task["ledger_profile"]
    return row


def build_s1_config(profile: str, seeds: int, duration: float) -> dict:
    base = yaml.safe_load((ROOT / "configs" / "s1_batch_interval.yaml").read_text())
    cfg = copy.deepcopy(base)
    cfg["seeds"] = list(range(seeds))
    cfg["duration_s"] = duration
    cfg["warmup_s"] = min(float(cfg.get("warmup_s", 60)), duration * 0.1)
    cfg["lambda_levels"] = [50]
    cfg["batch_sizes"] = list(S1_BATCH_SIZES)
    cfg["intervals_s"] = [15]
    cfg["include_baseline"] = False
    cfg["audit_strategies"] = None
    cfg["tamper_scenarios"] = None
    cfg["ledger"] = {
        "profile": profile,
        "max_retries": 3,
        "retry_delay_s": 0.5,
    }
    return cfg


def build_s3_config(profile: str, seeds: int, duration: float) -> dict:
    base = yaml.safe_load((ROOT / "configs" / "s3_combined.yaml").read_text())
    cfg = copy.deepcopy(base)
    cfg["seeds"] = list(range(seeds))
    cfg["duration_s"] = duration
    cfg["warmup_s"] = min(float(cfg.get("warmup_s", 60)), duration * 0.1)
    cfg["compromise_time_range_s"] = [0.2 * duration, 0.5 * duration]
    cfg["ledger"] = {
        "profile": profile,
        "max_retries": 3,
        "retry_delay_s": 0.5,
    }
    cfg["policies"] = list(cfg.get("policies", ["anchor_all", "reject_pending", "anchor_mark_revoked"]))
    return cfg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--duration-s1", type=float, default=600.0)
    ap.add_argument("--duration-s3", type=float, default=600.0)
    ap.add_argument("--profiles", nargs="*", default=["fast", "normal", "slow", "congested"])
    ap.add_argument("--skip-s3", action="store_true")
    args = ap.parse_args()

    seeds = list(range(args.seeds))
    profiles = list(args.profiles)
    tasks: list[dict] = []
    s1_cfgs = {}
    for profile in profiles:
        cfg = build_s1_config(profile, args.seeds, args.duration_s1)
        s1_cfgs[profile] = cfg
        for seed in seeds:
            for b in S1_BATCH_SIZES:
                tasks.append({
                    "kind": "s1", "ledger_profile": profile, "cfg": cfg,
                    "spec": {"batch_size": b, "interval_s": 15.0, "lambda_global": 50.0,
                             "seed": seed, "baseline": False},
                })
    if not args.skip_s3:
        for profile in profiles:
            cfg = build_s3_config(profile, args.seeds, args.duration_s3)
            for policy in cfg["policies"]:
                for seed in seeds:
                    tasks.append({
                        "kind": "s3", "ledger_profile": profile, "cfg": cfg,
                        "spec": {"policy": policy, "seed": seed},
                    })

    t0 = time.time()
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = [ex.submit(_worker, t) for t in tasks]
        for i, fut in enumerate(as_completed(futs), start=1):
            rows.append(fut.result())
            if i % 20 == 0 or i == len(tasks):
                print(f"sensitivity: {i}/{len(tasks)} runs done ({time.time() - t0:.1f}s)")
    out_dir = ROOT / "results" / "sensitivity"
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "runs.csv", index=False)

    summary_rows = []
    metrics_s1 = ["anchor_latency_p50_s", "anchor_latency_p95_s", "throughput_rec_s",
                  "detected", "detection_delay_s", "n_failed_anchors", "ledger_tx_retries"]
    metrics_s3 = ["ledger_commit_latency_median_s", "ledger_commit_latency_during_attack_median_s",
                  "pending_at_revocation", "pending_anchored", "pending_rejected", "pending_marked",
                  "integrity_ok", "n_failed_anchors", "throughput_rec_s"]
    s1 = df[df["sensitivity_family"] == "s1"]
    for (profile, b), g in s1.groupby(["ledger_profile", "batch_size"]):
        row = {"family": "s1", "ledger_profile": profile, "batch_size": b, "n": len(g)}
        for m in metrics_s1:
            if m in g:
                row[f"{m}_mean"] = g[m].mean()
                row[f"{m}_std"] = g[m].std(ddof=1) if len(g) > 1 else 0.0
                row[f"{m}_median"] = g[m].median()
        summary_rows.append(row)
    s3 = df[df["sensitivity_family"] == "s3"]
    for (profile, policy), g in s3.groupby(["ledger_profile", "policy"]):
        row = {"family": "s3", "ledger_profile": profile, "policy": policy, "n": len(g)}
        for m in metrics_s3:
            if m in g:
                row[f"{m}_mean"] = g[m].mean()
                row[f"{m}_std"] = g[m].std(ddof=1) if len(g) > 1 else 0.0
                row[f"{m}_median"] = g[m].median()
        summary_rows.append(row)
    pd.DataFrame(summary_rows).to_csv(out_dir / "summary.csv", index=False)
    print(f"wrote {out_dir / 'runs.csv'} ({len(df)} rows) and summary.csv ({len(summary_rows)} groups)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
