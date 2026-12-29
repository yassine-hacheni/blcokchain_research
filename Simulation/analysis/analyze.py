"""Aggregate raw experiment CSVs -> statistics tables + figures.

Reads (when present):
  results/s1/runs.csv            main batching / anchoring experiment
  results/s1_audit/runs.csv      audit-strategy comparison
  results/s1_tamper/runs.csv     tampering-scenario comparison
  results/s1_queue/runs.csv      gateway capacity / queueing loads
  results/s2/runs.csv            revocation strategy comparison
  results/s2_profiles/runs.csv   multi-device / intermittent / ... attacks
  results/s2_reputation/runs.csv EWMA vs sliding-window / threshold sweeps
  results/s3/runs.csv            combined anchoring + revocation policies

Statistics: mean/std/median/IQR/p95 + bootstrap 95% CI of the mean, paired
Wilcoxon signed-rank tests on identical seeds, bootstrap 95% CI for the
median paired difference, Cliff's delta effect size, Holm correction.

Run from repo root:  python analysis/analyze.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# --------------------------------------------------------------------- stats
def holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = np.argsort(pvals)
    adj = np.empty(m)
    running = 0.0
    for rank, idx in enumerate(order):
        val = (m - rank) * pvals[idx]
        running = max(running, val)
        adj[idx] = min(running, 1.0)
    return list(adj)


def describe(values) -> dict:
    s = pd.to_numeric(pd.Series(values), errors="coerce").dropna().to_numpy(dtype=float)
    n = len(s)
    if n == 0:
        nan = float("nan")
        return {"n": 0, "mean": nan, "std": nan, "median": nan, "q25": nan,
                "q75": nan, "p95": nan, "ci95_low": nan, "ci95_high": nan}
    mean = float(np.mean(s))
    std = float(np.std(s, ddof=1)) if n > 1 else 0.0
    if n > 1 and std > 0:
        rng = np.random.default_rng(0)
        boots = [np.mean(rng.choice(s, size=n, replace=True)) for _ in range(1000)]
        lo, hi = np.percentile(boots, [2.5, 97.5])
    else:
        lo = hi = mean
    return {
        "n": n, "mean": mean, "std": std, "median": float(np.median(s)),
        "q25": float(np.percentile(s, 25)), "q75": float(np.percentile(s, 75)),
        "p95": float(np.percentile(s, 95)), "ci95_low": float(lo), "ci95_high": float(hi),
    }


def cliffs_delta(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if len(a) == 0 or len(b) == 0:
        return float("nan")
    diff = a[:, None] - b[None, :]
    gt = np.sum(diff > 0)
    lt = np.sum(diff < 0)
    return float((gt - lt) / (len(a) * len(b)))


def paired_rank_biserial(diffs: np.ndarray) -> float:
    """Matched-pairs rank-biserial correlation in [-1, 1] (Wilcoxon effect size)."""
    d = np.asarray(diffs, dtype=float)
    d = d[d != 0]
    if len(d) == 0:
        return 0.0
    ranks = stats.rankdata(np.abs(d))
    r_plus = float(np.sum(ranks[d > 0]))
    r_minus = float(np.sum(ranks[d < 0]))
    denom = r_plus + r_minus
    return float((r_plus - r_minus) / denom) if denom > 0 else 0.0


def paired_test(series_a, series_b, metric: str = "") -> dict:
    """Paired by seed index. Returns median diff (a-b), bootstrap CI, Wilcoxon p, effect sizes."""
    a = series_a.rename("a")
    b = series_b.rename("b")
    joined = pd.concat([a, b], axis=1).dropna()
    if len(joined) < 3:
        return {"n": len(joined), "metric": metric, "mean_a": float("nan"),
                "mean_b": float("nan"), "median_diff": float("nan"),
                "ci_low": float("nan"), "ci_high": float("nan"),
                "p_value": float("nan"), "effect_size_rank_biserial": float("nan"),
                "effect_size_cliffs_delta": float("nan"),
                "all_zero": bool(len(joined) == 0)}
    av = joined["a"].to_numpy(dtype=float)
    bv = joined["b"].to_numpy(dtype=float)
    diffs = av - bv
    if np.all(diffs == 0):
        return {"n": len(joined), "metric": metric, "mean_a": float(np.mean(av)),
                "mean_b": float(np.mean(bv)), "median_diff": 0.0, "ci_low": 0.0,
                "ci_high": 0.0, "p_value": float("nan"),
                "effect_size_rank_biserial": 0.0, "effect_size_cliffs_delta": 0.0,
                "all_zero": True}
    try:
        p = float(stats.wilcoxon(av, bv).pvalue)
    except ValueError:
        p = float("nan")
    rng = np.random.default_rng(0)
    boots = []
    for _ in range(2000):
        sample = rng.choice(diffs, size=len(diffs), replace=True)
        boots.append(np.median(sample))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {
        "n": len(joined), "metric": metric, "mean_a": float(np.mean(av)),
        "mean_b": float(np.mean(bv)), "median_diff": float(np.median(diffs)),
        "ci_low": float(lo), "ci_high": float(hi), "p_value": p,
        "effect_size_rank_biserial": paired_rank_biserial(diffs),
        "effect_size_cliffs_delta": cliffs_delta(av, bv), "all_zero": False,
    }


def _add_holm(stats_rows: list[dict], comparisons: list[dict]) -> None:
    if not comparisons:
        return
    adj = holm([c["p_value"] if not math.isnan(c["p_value"]) else 1.0 for c in comparisons])
    for c, p_adj in zip(comparisons, adj):
        c["p_value_holm"] = p_adj
    stats_rows.extend(comparisons)


def _metric_table(df: pd.DataFrame, group_cols: list[str], metric_cols: list[str]) -> pd.DataFrame:
    rows = []
    for keys, g in df.groupby(group_cols, dropna=False, sort=True):
        if not isinstance(keys, tuple):
            keys = (keys,)
        row = {c: v for c, v in zip(group_cols, keys)}
        for m in metric_cols:
            if m not in g.columns:
                continue
            st = describe(g[m])
            for k in ("mean", "std", "median", "q25", "q75", "p95", "ci95_low", "ci95_high"):
                row[f"{m}_{k}"] = st[k]
            row[f"{m}_n"] = st["n"]
        rows.append(row)
    return pd.DataFrame(rows)


def strategy_label(row) -> str:
    strat = str(row.get("strategy", ""))
    if strat == "reputation":
        method = str(row.get("method", "ewma") or "ewma")
        label = f"reputation {method}"
        if method == "ewma":
            label += f" alpha={row.get('alpha'):g}"
        if row.get("tau_mode") == "adaptive":
            return label + " adaptive tau"
        return label + f" tau={row.get('tau'):g}"
    if strat == "periodic":
        return f"periodic {float(row.get('periodic_s', 0)):g}s"
    prof = row.get("manual_profile")
    if isinstance(prof, str) and prof:
        return f"manual ({prof})"
    return "manual"


# ------------------------------------------------------------------------ S1
def analyze_s1(stats_rows: list[dict]) -> None:
    path = RESULTS / "s1" / "runs.csv"
    if not path.exists():
        print(f"skip S1: {path} not found")
        return
    df = pd.read_csv(path)
    if df.empty:
        print("skip S1: empty")
        return
    main = df[df.get("baseline", 0) == 0].copy() if "baseline" in df else df.copy()
    if main.empty:
        print("skip S1: no non-baseline rows")
        return
    # If multiple lambda levels are present, keep the first for B x T figures.
    lam_first = sorted(main["lambda_global"].dropna().unique())[0] if "lambda_global" in main else None
    main_lam = main[main["lambda_global"] == lam_first] if lam_first is not None else main



    agg = main_lam.groupby(["batch_size", "interval_s"]).median(numeric_only=True).reset_index()

    comparisons = []
    # T = 15 and 30 s give exactly the same runs as T = 5 s at this load.
    for t_val, g in main_lam[main_lam["interval_s"] <= 5].groupby("interval_s"):
        bs = sorted(g["batch_size"].unique())
        if len(bs) < 2:
            continue
        a = g[g.batch_size == bs[-1]].set_index("seed")["detection_delay_s"]
        b = g[g.batch_size == bs[0]].set_index("seed")["detection_delay_s"]
        comparisons.append({
            "family": "s1_detection_delay",
            "comparison": f"B={bs[-1]:g} vs B={bs[0]:g} at T={t_val:g}s",
            **paired_test(a, b, "detection_delay_s"),
        })
        a2 = g[g.batch_size == bs[-1]].set_index("seed")["ledger_bytes_per_record"]
        b2 = g[g.batch_size == bs[0]].set_index("seed")["ledger_bytes_per_record"]
        comparisons.append({
            "family": "s1_ledger_bytes",
            "comparison": f"B={bs[-1]:g} vs B={bs[0]:g} at T={t_val:g}s",
            **paired_test(a2, b2, "ledger_bytes_per_record"),
        })
    _add_holm(stats_rows, comparisons)

    metric_cols = [
        "throughput_rec_s", "offered_rate_rec_s", "latency_p50_s", "latency_p95_s",
        "queue_wait_mean_s", "queue_len_mean", "queue_len_max", "queue_dropped",
        "anchor_latency_p50_s", "anchor_latency_p95_s", "detected", "detection_delay_s",
        "audit_records_checked", "audit_workload_records_per_s", "audit_cpu_ms",
        "ledger_bytes_per_record", "cpu_per_record_ms",
    ]
    summ = _metric_table(main, ["batch_size", "interval_s"], metric_cols)
    summ.to_csv(RESULTS / "s1_summary.csv", index=False)
    print(f"S1: {len(df)} rows -> figures + results/s1_summary.csv")


# --------------------------------------------------------------- S1 variants
def analyze_s1_audit(stats_rows: list[dict]) -> None:
    path = RESULTS / "s1_audit" / "runs.csv"
    if not path.exists():
        return
    df = pd.read_csv(path)
    if df.empty or "audit_strategy" not in df:
        return
    metrics = ["detected", "detection_delay_s", "audit_records_checked",
               "audit_proofs_checked", "audit_workload_records_per_s", "audit_cpu_ms",
               "audit_n_runs", "queue_wait_mean_s"]
    summ = _metric_table(df, ["audit_strategy"], metrics)
    summ.to_csv(RESULTS / "s1_audit_summary.csv", index=False)

    strat = df.groupby("audit_strategy").agg(
        detection_rate=("detected", "mean"),
        delay_median=("detection_delay_s", "median"),
        workload=("audit_workload_records_per_s", "mean"),
        cpu_ms=("audit_cpu_ms", "mean"),
    ).reset_index()

    comps = []
    if "hybrid" in set(df["audit_strategy"]):
        ref = df[df.audit_strategy == "hybrid"].set_index("seed")["detected"]
        for other in ("verify_after_commit", "periodic_full", "random_sampling", "on_demand"):
            if other not in set(df["audit_strategy"]):
                continue
            o = df[df.audit_strategy == other].set_index("seed")
            comps.append({"family": "s1_audit_detected", "comparison": f"hybrid vs {other}",
                          **paired_test(ref, o["detected"], "detected")})
            comps.append({"family": "s1_audit_cpu", "comparison": f"hybrid vs {other}",
                          **paired_test(df[df.audit_strategy == "hybrid"].set_index("seed")["audit_cpu_ms"],
                                        o["audit_cpu_ms"], "audit_cpu_ms")})
    _add_holm(stats_rows, comps)
    print(f"S1 audit: {len(df)} rows -> results/s1_audit_summary.csv")


def analyze_s1_tamper(stats_rows: list[dict]) -> None:
    path = RESULTS / "s1_tamper" / "runs.csv"
    if not path.exists():
        return
    df = pd.read_csv(path)
    if df.empty or "tamper_scenario" not in df:
        return
    metrics = ["detected", "detection_delay_s", "n_tamper_events", "n_tampered_records",
               "n_ground_truth_tamper_labels", "audit_records_checked", "audit_cpu_ms"]
    summ = _metric_table(df, ["tamper_scenario"], metrics)
    summ.to_csv(RESULTS / "s1_tamper_summary.csv", index=False)
    agg = df.groupby("tamper_scenario").agg(
        detection_rate=("detected", "mean"),
        delay_median=("detection_delay_s", "median"),
        events=("n_tamper_events", "mean"),
    ).reset_index()
    print(f"S1 tamper: {len(df)} rows -> results/s1_tamper_summary.csv")


def analyze_s1_queue(stats_rows: list[dict]) -> None:
    path = RESULTS / "s1_queue" / "runs.csv"
    if not path.exists():
        return
    df = pd.read_csv(path)
    if df.empty or "lambda_global" not in df:
        return
    metrics = ["offered_rate_rec_s", "throughput_rec_s", "drop_rate", "queue_dropped",
               "queue_overflows", "queue_wait_mean_s", "queue_wait_p95_s", "queue_len_mean",
               "queue_len_max", "latency_p95_s"]
    summ = _metric_table(df, ["lambda_global"], metrics)
    summ.to_csv(RESULTS / "s1_queue_summary.csv", index=False)
    agg = df.groupby("lambda_global").agg(
        offered=("offered_rate_rec_s", "mean"),
        accepted=("throughput_rec_s", "mean"),
        accepted_std=("throughput_rec_s", "std"),
        dropped=("queue_dropped", "mean"),
        wait=("queue_wait_mean_s", "mean"),
        qlen=("queue_len_mean", "mean"),
    ).reset_index()
    print(f"S1 queue: {len(df)} rows -> results/s1_queue_summary.csv")


# ------------------------------------------------------------------------ S2
S2_METRICS = [
    "detected", "malicious_accepted", "malicious_accepted_rate", "damage_window_s",
    "fp_rate", "fp_devices", "fn_rate", "accepted_ratio", "throughput_rec_s",
    "compromised_revocation_rate", "n_compromised_devices", "n_compromised_revoked",
    "n_revoked_before_compromise", "queue_dropped", "benign_reputation_dips",
    "benign_recovery_time_mean_s",
]


def _s2_comparisons(df: pd.DataFrame, family: str, stats_rows: list[dict]) -> None:
    """Reputation vs periodic and vs the normal manual operator in every attack condition.

    W exists only for detected attacks, so its pairs are the seeds detected by
    both strategies. malicious_accepted exists for all seeds (undetected
    attacks count until the end of the run). One Holm family per metric.
    """
    attack = df[df["n_compromised_devices"] > 0]
    for metric in ("damage_window_s", "malicious_accepted"):
        comps = []
        for sub, g in attack.groupby("subscenario", sort=True):
            others = {
                "periodic": g[g.strategy == "periodic"],
                "manual (normal)": g[(g.strategy == "manual") & (g.manual_profile == "normal")],
            }
            for lab, ref in g[g.strategy == "reputation"].groupby("label"):
                for name, oth in others.items():
                    if len(oth):
                        comps.append({
                            "family": f"{family}_{metric}",
                            "comparison": f"{sub}: {lab} vs {name}",
                            **paired_test(ref.set_index("seed")[metric],
                                          oth.set_index("seed")[metric], metric),
                        })
        _add_holm(stats_rows, comps)


def analyze_s2(stats_rows: list[dict], name: str = "s2") -> None:
    path = RESULTS / name / "runs.csv"
    if not path.exists():
        print(f"skip {name}: {path} not found")
        return
    df = pd.read_csv(path)
    if df.empty:
        return
    df["label"] = df.apply(strategy_label, axis=1)
    _metric_table(df, ["subscenario", "label"], S2_METRICS).to_csv(
        RESULTS / f"{name}_summary.csv", index=False)
    _s2_comparisons(df, name, stats_rows)
    print(f"{name}: {len(df)} rows -> results/{name}_summary.csv")


# ------------------------------------------------------------------------ S3
def analyze_s3(stats_rows: list[dict]) -> None:
    path = RESULTS / "s3" / "runs.csv"
    if not path.exists():
        print(f"skip S3: {path} not found")
        return
    df = pd.read_csv(path)
    if df.empty or "policy" not in df:
        return
    metrics = [
        "detected", "compromised_revocation_rate", "malicious_accepted",
        "malicious_accepted_before_revocation", "malicious_accepted_rate",
        "pending_at_revocation", "pending_anchored", "pending_rejected",
        "pending_marked", "pending_failed_anchor", "pending_inflight_at_revocation",
        "pending_open_at_revocation", "fp_rate", "accepted_ratio", "throughput_rec_s",
        "ledger_commit_latency_median_s", "ledger_commit_latency_during_attack_median_s",
        "ledger_tx_retries", "ledger_failed_attempts", "integrity_ok",
        "integrity_records_checked", "audit_cpu_ms",
    ]
    summ = _metric_table(df, ["policy"], metrics)
    summ.to_csv(RESULTS / "s3_summary.csv", index=False)
    agg = df.groupby("policy").agg(
        pending=("pending_at_revocation", "mean"),
        anchored=("pending_anchored", "mean"),
        rejected=("pending_rejected", "mean"),
        marked=("pending_marked", "mean"),
        latency=("ledger_commit_latency_median_s", "mean"),
        integrity=("integrity_ok", "mean"),
    ).reset_index()

    comps = []
    policies = sorted(df["policy"].unique())
    for i in range(len(policies)):
        for j in range(i + 1, len(policies)):
            pa, pb = policies[i], policies[j]
            ga = df[df.policy == pa].set_index("seed")
            gb = df[df.policy == pb].set_index("seed")
            for metric in ("pending_anchored", "pending_rejected", "malicious_accepted",
                           "ledger_commit_latency_median_s"):
                if metric in ga and metric in gb:
                    comps.append({
                        "family": "s3_policy",
                        "comparison": f"{pa} vs {pb}",
                        **paired_test(ga[metric], gb[metric], metric),
                    })
    _add_holm(stats_rows, comps)
    print(f"S3: {len(df)} rows -> figures + results/s3_summary.csv")


def analyze_sensitivity(stats_rows: list[dict]) -> None:
    path = RESULTS / "sensitivity" / "runs.csv"
    if not path.exists():
        return
    df = pd.read_csv(path)
    if df.empty:
        return
    s1 = df[df.get("sensitivity_family") == "s1"]
    s3 = df[df.get("sensitivity_family") == "s3"]
    tables = []
    if len(s1):
        tables.append(_metric_table(
            s1, ["ledger_profile", "batch_size"],
            ["anchor_latency_p50_s", "anchor_latency_p95_s", "throughput_rec_s", "detected",
             "detection_delay_s", "n_failed_anchors", "ledger_tx_retries", "audit_cpu_ms"],
        ))
    if len(s3):
        tables.append(_metric_table(
            s3, ["ledger_profile", "policy"],
            ["ledger_commit_latency_median_s", "ledger_commit_latency_during_attack_median_s",
             "pending_at_revocation", "pending_anchored", "pending_rejected", "pending_marked",
             "integrity_ok", "n_failed_anchors", "throughput_rec_s"],
        ))
    if tables:
        pd.concat(tables, ignore_index=True).to_csv(RESULTS / "sensitivity_summary.csv", index=False)
    print(f"sensitivity: {len(df)} rows -> results/sensitivity_summary.csv")


def main() -> int:
    stats_rows: list[dict] = []
    analyze_s1(stats_rows)
    analyze_s1_audit(stats_rows)
    analyze_s1_tamper(stats_rows)
    analyze_s1_queue(stats_rows)
    for name in ("s2", "s2_profiles", "s2_reputation", "s2_threshold"):
        analyze_s2(stats_rows, name)
    analyze_s3(stats_rows)
    analyze_sensitivity(stats_rows)
    if stats_rows:
        out = RESULTS / "stats_summary.csv"
        table = pd.DataFrame(stats_rows)
        table.to_csv(out, index=False)
        cols = [c for c in ("family", "comparison", "metric", "n", "mean_a", "mean_b",
                            "median_diff", "ci_low", "ci_high", "p_value", "p_value_holm",
                            "effect_size_rank_biserial", "effect_size_cliffs_delta")
                if c in table.columns]
        print(table[cols].to_string(index=False))
        print(f"wrote {out}")
    from analysis import paper_figures
    paper_figures.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
