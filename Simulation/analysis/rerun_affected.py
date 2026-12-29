"""Rerun the experiments affected by the December 2026 audit fixes.

Every finished run is appended to results/_rerun/<name>.jsonl, so an
interrupted rerun resumes where it stopped. When an experiment is complete its
runs.csv is written in specification order. Seeds are fixed (0-29).

    python analysis/rerun_affected.py --jobs 6
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONFIGS = {"s3": "s3_combined", "s2_reputation": "s2_reputation", "s2_threshold": "s2_threshold"}


def build(name: str) -> list[dict]:
    from src.run import SCENARIOS
    if name == "sensitivity":
        from analysis import sensitivity as sn
        tasks = []
        for profile in ("fast", "normal", "slow", "congested"):
            cfg = sn.build_s1_config(profile, 30, 600.0)
            for b in sn.S1_BATCH_SIZES:
                for seed in range(30):
                    tasks.append({"kind": "s1", "ledger_profile": profile, "cfg": cfg, "spec": {
                        "batch_size": b, "interval_s": 15.0, "lambda_global": 50.0,
                        "seed": seed, "baseline": False}})
            cfg3 = sn.build_s3_config(profile, 30, 600.0)
            for policy in cfg3["policies"]:
                for seed in range(30):
                    tasks.append({"kind": "s3", "ledger_profile": profile, "cfg": cfg3,
                                  "spec": {"policy": policy, "seed": seed}})
        return tasks
    cfg = yaml.safe_load((ROOT / "configs" / f"{CONFIGS[name]}.yaml").read_text(encoding="utf-8"))
    return [{"kind": cfg["scenario"], "cfg": cfg, "spec": s}
            for s in SCENARIOS[cfg["scenario"]].build_specs(cfg)]


def work(job):
    name, i, task = job
    if name == "sensitivity":
        from analysis.sensitivity import _worker
        return name, i, _worker(task)
    from src.run import SCENARIOS
    row = SCENARIOS[task["kind"]].run_one(task["cfg"], task["spec"])
    row["scenario"] = task["kind"]
    return name, i, row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--only", nargs="*", default=["s3", "s2_reputation", "s2_threshold", "sensitivity"])
    args = ap.parse_args()
    cache = ROOT / "results" / "_rerun"
    cache.mkdir(parents=True, exist_ok=True)
    jobs, done, total = [], {}, {}
    for name in args.only:
        tasks = build(name)
        total[name], done[name] = len(tasks), {}
        path = cache / f"{name}.jsonl"
        if path.exists():
            for line in path.read_text().splitlines():
                rec = json.loads(line)
                done[name][rec["i"]] = rec["row"]
        jobs += [(name, i, t) for i, t in enumerate(tasks) if i not in done[name]]
    print({n: f"{len(done[n])}/{total[n]}" for n in total}, "to run:", len(jobs), flush=True)

    def finish(name):
        out = ROOT / "results" / name / "runs.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([done[name][i] for i in range(total[name])]).to_csv(out, index=False)
        print(f"COMPLETE {name}: {total[name]} rows -> {out}", flush=True)

    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        futs = [ex.submit(work, j) for j in jobs]
        for k, fut in enumerate(as_completed(futs), 1):
            name, i, row = fut.result()
            with (cache / f"{name}.jsonl").open("a") as fh:
                fh.write(json.dumps({"i": i, "row": row}) + "\n")
            done[name][i] = row
            if len(done[name]) == total[name]:
                finish(name)
            if k % 25 == 0:
                rate = (time.time() - t0) / k
                print(f"{k}/{len(jobs)} runs, {time.time() - t0:.0f}s, about {rate * (len(jobs) - k) / 60:.0f} min left", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
