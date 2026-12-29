"""CLI entry point: python -m src.run --config configs/<scenario>.yaml

Options: --quick (reduced grid/duration for demos), --seeds N (first N
configured seeds), --jobs N (parallel workers), --duration S override.
Deterministic metrics do not depend on --jobs; CPU-time columns are
real wall-clock measurements and naturally vary between runs.
"""
from __future__ import annotations

import argparse
import copy
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

from src.scenarios import s1_batch_interval, s2_revocation, s3_combined

SCENARIOS = {
    "s1": s1_batch_interval,
    "s2": s2_revocation,
    "s3": s3_combined,
}


def _apply_overrides(cfg: dict, args) -> dict:
    cfg = copy.deepcopy(cfg)
    if args.quick:
        if cfg.get("scenario") == "s1":
            cfg["duration_s"] = min(float(cfg["duration_s"]), 120.0)
            cfg["warmup_s"] = min(float(cfg.get("warmup_s", 0)), 10.0)
        else:
            dur = min(float(cfg["duration_s"]), 600.0)
            cfg["duration_s"] = dur
            cfg["warmup_s"] = min(float(cfg.get("warmup_s", 0)), 10.0)
            lo, hi = cfg.get("compromise_time_range_s", [300, 900])
            cfg["compromise_time_range_s"] = [0.2 * dur, 0.5 * dur]
        cfg["seeds"] = list(cfg["seeds"])[:3]
    if args.duration:
        cfg["duration_s"] = float(args.duration)
        if cfg.get("scenario") in ("s2", "s3"):
            lo, hi = cfg.get("compromise_time_range_s", [300, 900])
            if float(hi) >= float(args.duration):
                cfg["compromise_time_range_s"] = [0.2 * float(args.duration), 0.5 * float(args.duration)]
    if args.seeds:
        cfg["seeds"] = list(cfg["seeds"])[: int(args.seeds)]
    return cfg


def run_task(task: dict) -> dict:
    scenario = task["scenario"]
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario!r}")
    module = SCENARIOS[scenario]
    row = module.run_one(task["cfg"], task["spec"])
    for k in ("scenario",):
        row.setdefault(k, scenario)
    return row


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="trustchain-sim")
    p.add_argument("--config", required=True)
    p.add_argument("--quick", action="store_true")
    p.add_argument("--seeds", type=int, default=None)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--duration", type=float, default=None)
    p.add_argument("--output", default=None, help="output CSV path (overrides config)")
    args = p.parse_args(argv)

    cfg_raw = yaml.safe_load(Path(args.config).read_text())
    cfg = _apply_overrides(cfg_raw, args)
    scenario = cfg["scenario"]
    if scenario not in SCENARIOS:
        print(f"unknown scenario: {scenario!r}", file=sys.stderr)
        return 2
    module = SCENARIOS[scenario]
    specs = module.build_specs(cfg, quick=args.quick)
    tasks = [{"scenario": scenario, "cfg": cfg, "spec": s} for s in specs]
    if not tasks:
        print("no runs configured", file=sys.stderr)
        return 2

    print(f"scenario={scenario} runs={len(tasks)} quick={args.quick} jobs={args.jobs}")
    rows = []
    if args.jobs and args.jobs > 1:
        with ProcessPoolExecutor(max_workers=int(args.jobs)) as ex:
            for i, row in enumerate(ex.map(run_task, tasks, chunksize=1), 1):
                rows.append(row)
                print(f"[{i}/{len(tasks)}] seed={row.get('seed')}", flush=True)
    else:
        for i, task in enumerate(tasks, 1):
            row = run_task(task)
            rows.append(row)
            print(f"[{i}/{len(tasks)}] seed={row.get('seed')}", flush=True)

    out = Path(args.output or cfg.get("output_csv", f"results/{scenario}/runs.csv"))
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    print(f"wrote {out} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
