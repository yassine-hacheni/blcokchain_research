"""Read batch experiment CSV outputs and API run artifacts for the dashboard.

All dashboard metrics are derived directly from raw CSV/JSON experiment
outputs (traceability rule, plan section 12).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from backend.store import RESULTS_DIR, RUNS_DIR, get_run, list_runs

EXPERIMENT_DIRS = ("s1", "s2", "s3", "s1_audit", "s1_tamper", "s1_queue", "s2_profiles", "s2_reputation")


def _clean_value(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    if hasattr(v, "item"):
        try:
            return v.item()
        except Exception:
            pass
    return v


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return [{k: _clean_value(v) for k, v in rec.items()} for rec in df.to_dict(orient="records")]


def list_experiments() -> list[dict[str, Any]]:
    out = []
    if RESULTS_DIR.exists():
        for d in sorted(RESULTS_DIR.iterdir()):
            if not d.is_dir() or d.name in ("figures", "api", "fabric"):
                continue
            csv = d / "runs.csv"
            if csv.exists():
                try:
                    df = pd.read_csv(csv)
                    out.append({
                        "experiment": d.name,
                        "path": str(csv),
                        "rows": int(len(df)),
                        "columns": list(df.columns),
                        "scenario": _scenario_of(df),
                    })
                except Exception:
                    continue
    return out


def _scenario_of(df: pd.DataFrame) -> str:
    if "scenario" in df.columns and len(df):
        return str(df["scenario"].iloc[0])
    if "policy" in df.columns:
        return "s3"
    if "strategy" in df.columns:
        return "s2"
    return "s1"


def load_experiment_df(experiment: str) -> pd.DataFrame | None:
    if experiment == "api":
        return None
    csv = RESULTS_DIR / experiment / "runs.csv"
    if not csv.exists():
        return None
    return pd.read_csv(csv)


def _apply_filters(
    df: pd.DataFrame,
    seed: int | None = None,
    subscenario: str | None = None,
    attack_type: str | None = None,
    strategy: str | None = None,
    method: str | None = None,
    policy: str | None = None,
    tamper_scenario: str | None = None,
    audit_strategy: str | None = None,
) -> pd.DataFrame:
    if seed is not None and "seed" in df.columns:
        df = df[df["seed"] == seed]
    if subscenario and "subscenario" in df.columns:
        df = df[df["subscenario"] == subscenario]
    if attack_type and "attack_type" in df.columns:
        df = df[df["attack_type"] == attack_type]
    elif attack_type and "tamper_scenario" in df.columns:
        df = df[df["tamper_scenario"] == attack_type]
    if strategy and "strategy" in df.columns:
        df = df[df["strategy"] == strategy]
    if method and "method" in df.columns:
        df = df[df["method"] == method]
    if policy and "policy" in df.columns:
        df = df[df["policy"] == policy]
    if tamper_scenario and "tamper_scenario" in df.columns:
        df = df[df["tamper_scenario"] == tamper_scenario]
    if audit_strategy and "audit_strategy" in df.columns:
        df = df[df["audit_strategy"] == audit_strategy]
    return df


def get_filters(experiment: str | None = None) -> dict[str, Any]:
    dfs = []
    for exp in ([experiment] if experiment else [e["experiment"] for e in list_experiments()]):
        if not exp:
            continue
        df = load_experiment_df(exp)
        if df is not None:
            dfs.append(df)
    if not dfs:
        return {"experiments": [], "seeds": [], "subscenarios": [], "attack_types": [],
                "strategies": [], "methods": [], "policies": []}
    df = pd.concat(dfs, ignore_index=True, sort=False)

    def uniq(col: str) -> list[Any]:
        if col not in df.columns:
            return []
        vals = df[col].dropna().unique().tolist()
        try:
            vals = sorted(vals)
        except Exception:
            vals = sorted(vals, key=str)
        return [_clean_value(v) for v in vals]

    attack_types = sorted(set(uniq("subscenario")) | set(uniq("tamper_scenario")))
    return {
        "experiments": [e["experiment"] for e in list_experiments()],
        "seeds": uniq("seed"),
        "subscenarios": uniq("subscenario"),
        "attack_types": attack_types,
        "strategies": uniq("strategy"),
        "methods": uniq("method"),
        "policies": uniq("policy"),
        "audit_strategies": uniq("audit_strategy"),
        "tamper_scenarios": uniq("tamper_scenario"),
        "batch_sizes": uniq("batch_size"),
        "intervals_s": uniq("interval_s"),
        "lambda_levels": uniq("lambda_global"),
    }


def get_rows(
    experiment: str,
    seed: int | None = None,
    subscenario: str | None = None,
    attack_type: str | None = None,
    strategy: str | None = None,
    method: str | None = None,
    policy: str | None = None,
    tamper_scenario: str | None = None,
    audit_strategy: str | None = None,
    limit: int = 2000,
    offset: int = 0,
) -> dict[str, Any]:
    df = load_experiment_df(experiment)
    if df is None:
        return {"experiment": experiment, "total": 0, "columns": [], "rows": []}
    df = _apply_filters(df, seed, subscenario, attack_type, strategy, method, policy,
                        tamper_scenario, audit_strategy)
    total = len(df)
    page = df.iloc[offset:offset + limit]
    return {
        "experiment": experiment,
        "total": int(total),
        "columns": list(df.columns),
        "rows": _records(page),
    }


def _metric_summary(df: pd.DataFrame) -> dict[str, Any]:
    metric_cols = [
        c for c in (
            "throughput_rec_s", "offered_rate_rec_s", "drop_rate", "latency_p50_s",
            "latency_p95_s", "latency_p99_s", "queue_wait_mean_s", "queue_wait_p95_s",
            "queue_len_mean", "queue_len_max", "anchor_latency_p50_s", "anchor_latency_p95_s",
            "detection_rate", "detection_delay_s", "audit_records_checked",
            "audit_workload_records_per_s", "audit_cpu_ms", "damage_window_s",
            "malicious_accepted", "malicious_accepted_before_revocation", "fp_rate",
            "fn_rate", "accepted_ratio", "n_compromised_devices", "n_compromised_revoked",
            "pending_at_revocation", "pending_anchored", "pending_rejected", "pending_marked",
            "ledger_commit_latency_median_s", "ledger_commit_latency_during_attack_median_s",
            "integrity_ok", "n_anchors", "ledger_bytes_per_record", "cpu_per_record_ms",
        )
        if c in df.columns
    ]
    metrics = {}
    for c in metric_cols:
        s = pd.to_numeric(df[c], errors="coerce")
        if s.notna().any():
            metrics[c] = {
                "mean": _clean_value(float(s.mean())),
                "std": _clean_value(float(s.std(ddof=1))) if len(s.dropna()) > 1 else 0.0,
                "median": _clean_value(float(s.median())),
                "p95": _clean_value(float(s.quantile(0.95))),
                "n": int(s.notna().sum()),
            }
    return metrics


def dashboard_summary(
    experiment: str,
    seed: int | None = None,
    subscenario: str | None = None,
    attack_type: str | None = None,
    strategy: str | None = None,
    method: str | None = None,
    policy: str | None = None,
    tamper_scenario: str | None = None,
    audit_strategy: str | None = None,
) -> dict[str, Any]:
    df = load_experiment_df(experiment)
    if df is None:
        return {"experiment": experiment, "total_rows": 0, "metrics": {}, "groups": []}
    df = _apply_filters(df, seed, subscenario, attack_type, strategy, method, policy,
                        tamper_scenario, audit_strategy)
    group_cols = [c for c in (
        "batch_size", "interval_s", "lambda_global", "tamper_scenario", "audit_strategy",
        "subscenario", "strategy", "method", "alpha", "tau", "manual_profile", "periodic_s",
        "policy", "tau_mode",
    ) if c in df.columns and df[c].nunique(dropna=True) > 0]
    groups = []
    if group_cols and len(df):
        for keys, g in df.groupby(group_cols, dropna=False, sort=True):
            if not isinstance(keys, tuple):
                keys = (keys,)
            label = ", ".join(f"{c}={_clean_value(v)}" for c, v in zip(group_cols, keys))
            groups.append({
                "label": label,
                "key": {c: _clean_value(v) for c, v in zip(group_cols, keys)},
                "n": int(len(g)),
                "metrics": _metric_summary(g),
            })
    return {
        "experiment": experiment,
        "total_rows": int(len(df)),
        "metrics": _metric_summary(df),
        "groups": groups,
        "columns": list(df.columns),
    }


def compare_experiments(specs: list[dict[str, Any]]) -> dict[str, Any]:
    """Side-by-side summary for [{experiment, filters...}, ...] (or API run ids)."""
    out = []
    for spec in specs:
        exp = spec.get("experiment", "s1")
        summary = dashboard_summary(
            exp,
            seed=spec.get("seed"),
            subscenario=spec.get("subscenario"),
            attack_type=spec.get("attack_type"),
            strategy=spec.get("strategy"),
            method=spec.get("method"),
            policy=spec.get("policy"),
            tamper_scenario=spec.get("tamper_scenario"),
            audit_strategy=spec.get("audit_strategy"),
        )
        out.append({"spec": spec, **summary})
    return {"comparisons": out}


def export_rows(experiment: str, fmt: str = "csv", **filters) -> tuple[str, bytes]:
    df = load_experiment_df(experiment)
    if df is None:
        return "text/plain", b"experiment not found\n"
    df = _apply_filters(
        df, filters.get("seed"), filters.get("subscenario"), filters.get("attack_type"),
        filters.get("strategy"), filters.get("method"), filters.get("policy"),
        filters.get("tamper_scenario"), filters.get("audit_strategy"),
    )
    if fmt == "json":
        return "application/json", json.dumps(_records(df), indent=2).encode("utf-8")
    return "text/csv", df.to_csv(index=False).encode("utf-8")


def get_run_results(run_id: str) -> dict[str, Any] | None:
    run = get_run(run_id)
    if run is None:
        return None
    csv_path = Path(run["results_csv"]) if run.get("results_csv") else RUNS_DIR / run_id / "runs.csv"
    rows = []
    columns = []
    if csv_path.exists():
        df = pd.read_csv(csv_path)
        columns = list(df.columns)
        rows = _records(df)
    trace_dir = RUNS_DIR / run_id / "traces"
    timeseries = _load_traces(trace_dir)
    return {**run, "rows": rows, "columns": columns, "timeseries": timeseries}


def _load_traces(trace_dir: Path) -> dict[str, Any]:
    if not trace_dir.exists():
        return {}
    out: dict[str, Any] = {"queue": [], "reputation": [], "throughput": []}
    for p in sorted(trace_dir.glob("*.json")):
        try:
            data = json.loads(p.read_text())
        except Exception:
            continue
        for key in ("queue", "reputation", "throughput"):
            vals = data.get(key)
            if isinstance(vals, list):
                out[key].extend(vals)
    # cap trace size for API responses
    for key in out:
        out[key] = out[key][:5000]
    return out
