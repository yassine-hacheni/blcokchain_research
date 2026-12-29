"""Why is mean W 38 s in the main S2 run but 85 s in the sweep? Change one factor at a time.

S2-a, EWMA alpha=0.9, tau=0.6, 30 seeds per variant.  Usage: python analysis/burst_weight_test.py [jobs]
Writes results/burst_weight_test/runs.csv
"""
import copy
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.scenarios import s2_revocation as s2  # noqa: E402


def variants():
    main = yaml.safe_load((ROOT / "configs/s2_revocation.yaml").read_text(encoding="utf-8"))
    sweep = yaml.safe_load((ROOT / "configs/s2_reputation.yaml").read_text(encoding="utf-8"))
    out = {"main": main}
    c = copy.deepcopy(main); c["reputation"]["severity_weights"]["burst"] = 0.5; out["main, burst weight 0.5"] = c
    c = copy.deepcopy(main); c.update(duration_s=450, warmup_s=45, compromise_time_range_s=[100, 225]); out["main, sweep timing"] = c
    c = copy.deepcopy(main); c["benign_rate_mode"] = "mixed"; out["main, mixed benign rate"] = c
    out["sweep"] = sweep
    c = copy.deepcopy(sweep); c["reputation"]["severity_weights"]["burst"] = 1.0; out["sweep, burst weight 1.0"] = c
    return out


def one(a):
    tag, cfg, spec = a
    r = s2.run_one(cfg, spec)
    return {"variant": tag, "seed": spec["seed"], "detected": r["detected"], "damage_window_s": r["damage_window_s"]}


def main():
    tasks = [(t, c, s) for t, c in variants().items() for s in s2.build_specs(c)
             if s["subscenario"] == "s2a" and s["method"] == "ewma" and s["tau"] == 0.6 and not s.get("adaptive_tau")]
    with ProcessPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 4) as ex:
        df = pd.DataFrame(ex.map(one, tasks))
    out = ROOT / "results" / "burst_weight_test"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "runs.csv", index=False)
    print(df.groupby("variant").agg(n=("seed", "size"), detected=("detected", "sum"),
                                    mean_W=("damage_window_s", "mean"), median_W=("damage_window_s", "median")).round(1))


if __name__ == "__main__":
    main()
