#!/usr/bin/env python3
"""Compare measured Hyperledger Fabric anchor latency with the simulated ledger.

Reads:
  * results/fabric/fabric_benchmark.csv          (real Fabric prototype rows:
      seq, submit_time_iso, latency_ms, ok, error, tx_id, block_number,
      root_hex, n_records)
  * optionally results/s1/runs.csv (or results/api/runs/*), looking for the
    simulated ledger columns ``anchor_latency_mean_s`` / ``anchor_latency_p50_s``
    (and ``anchor_latency_p95_s`` / ``anchor_latency_p99_s`` if present).

Writes / prints:
  * results/fabric/comparison.csv with columns
      source,label,n,mean_ms,p50_ms,p95_ms,p99_ms,notes

IMPORTANT
---------
The two rows in the output are NOT the same kind of measurement:

  * real_fabric_prototype  -- latency measured on a small local Hyperledger
    Fabric test network (endorsement + ordering + commit wait).
  * simulated_simpy_ledger -- summary statistics from the SimPy ledger model
    in src/core/ledger.py (configurable log-normal latency profiles). These
    numbers are simulated, not measured on Fabric, and are kept in a separate
    row labelled as such.

Requires only the Python standard library; if pandas is installed it is used
for CSV reading, otherwise the ``csv`` module is used.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FABRIC_CSV = os.path.join(REPO_ROOT, "results", "fabric", "fabric_benchmark.csv")
DEFAULT_SUMMARY_JSON = os.path.join(REPO_ROOT, "results", "fabric", "fabric_benchmark_summary.json")
DEFAULT_OUT_CSV = os.path.join(REPO_ROOT, "results", "fabric", "comparison.csv")
DEFAULT_S1_RUNS = os.path.join(REPO_ROOT, "results", "s1", "runs.csv")
DEFAULT_API_RUNS_DIR = os.path.join(REPO_ROOT, "results", "api", "runs")

FABRIC_SOURCE = "real_fabric_prototype"
SIM_SOURCE = "simulated_simpy_ledger"

OUTPUT_COLUMNS = [
    "source",
    "label",
    "n",
    "mean_ms",
    "p50_ms",
    "p95_ms",
    "p99_ms",
    "notes",
]


# ---------------------------------------------------------------------------
# CSV loading (pandas if available, stdlib csv fallback)
# ---------------------------------------------------------------------------
def read_csv_rows(path: str) -> List[Dict[str, str]]:
    """Read a CSV file into a list of dicts with string values."""
    try:
        import pandas as pd  # type: ignore

        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        return [
            {str(key): ("" if value is None else str(value)) for key, value in row.items()}
            for row in frame.to_dict(orient="records")
        ]
    except ImportError:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            return [
                {str(key): ("" if value is None else str(value)) for key, value in row.items()}
                for row in reader
            ]


def to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).strip()
        if not text or text.lower() in {"nan", "none", "null", "na", "n/a"}:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    return number if math.isfinite(number) else None


def is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "t", "ok", "success"}


def percentile(sorted_values: Sequence[float], p: float) -> Optional[float]:
    """Linear-interpolated percentile (same convention as numpy's default)."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    rank = (p / 100.0) * (len(sorted_values) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return float(sorted_values[lo])
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (rank - lo))


def mean_or_none(values: Sequence[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def fmt_ms(value: Optional[float]) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{value:.3f}"


# ---------------------------------------------------------------------------
# Fabric rows
# ---------------------------------------------------------------------------
def load_benchmark_meta(summary_path: str) -> Dict[str, Any]:
    """Optionally read run metadata (concurrency, channel, ...) for the notes."""
    try:
        with open(summary_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def build_fabric_row(fabric_csv: str, summary_json: str) -> Dict[str, str]:
    if not os.path.isfile(fabric_csv):
        raise FileNotFoundError(
            f"Fabric benchmark CSV not found: {fabric_csv}\n"
            "Run the real-Fabric benchmark first: bash fabric/scripts/run_benchmark.sh --n 50"
        )
    rows = read_csv_rows(fabric_csv)
    latencies: List[float] = []
    n_ok = 0
    n_failed = 0
    for row in rows:
        ok = is_truthy(row.get("ok", ""))
        latency = to_float(row.get("latency_ms"))
        if ok and latency is not None:
            n_ok += 1
            latencies.append(latency)
        else:
            n_failed += 1

    latencies.sort()
    mean_ms = mean_or_none(latencies)
    p50_ms = percentile(latencies, 50)
    p95_ms = percentile(latencies, 95)
    p99_ms = percentile(latencies, 99)

    meta = load_benchmark_meta(summary_json)
    config = meta.get("config", {}) if isinstance(meta.get("config"), dict) else {}
    summary = meta.get("summary", {}) if isinstance(meta.get("summary"), dict) else {}
    note_bits = [
        "MEASURED on local Hyperledger Fabric test network",
        "successful submissions only",
        f"attempted={n_ok + n_failed}",
        f"failed={n_failed}",
    ]
    if config:
        if config.get("concurrency") is not None:
            note_bits.append(f"concurrency={config.get('concurrency')}")
        if config.get("channel"):
            note_bits.append(f"channel={config.get('channel')}")
        if config.get("chaincode"):
            note_bits.append(f"chaincode={config.get('chaincode')}")
        if config.get("outage_test"):
            note_bits.append("outage_test=true")
    if summary.get("throughput_tx_s") is not None:
        note_bits.append(f"throughput_tx_s={summary.get('throughput_tx_s')}")
    note_bits.append("small local prototype, not a large-scale benchmark")

    return {
        "source": FABRIC_SOURCE,
        "label": "Local Fabric test-network: measured anchor submission-to-commit latency",
        "n": str(n_ok),
        "mean_ms": fmt_ms(mean_ms),
        "p50_ms": fmt_ms(p50_ms),
        "p95_ms": fmt_ms(p95_ms),
        "p99_ms": fmt_ms(p99_ms),
        "notes": "; ".join(note_bits),
    }


# ---------------------------------------------------------------------------
# Simulated rows
# ---------------------------------------------------------------------------
def discover_sim_csvs(explicit: Optional[Sequence[str]], s1_runs: str, api_runs_dir: str) -> List[str]:
    if explicit:
        found: List[str] = []
        for item in explicit:
            if os.path.isdir(item):
                found.extend(sorted(glob.glob(os.path.join(item, "**", "*.csv"), recursive=True)))
            else:
                matches = sorted(glob.glob(item))
                if matches:
                    found.extend(m for m in matches if os.path.isfile(m))
                elif os.path.isfile(item):
                    found.append(item)
        # Preserve order, drop duplicates.
        seen = set()
        unique = []
        for path in found:
            resolved = os.path.abspath(path)
            if resolved not in seen:
                seen.add(resolved)
                unique.append(resolved)
        return unique

    if os.path.isfile(s1_runs):
        return [os.path.abspath(s1_runs)]
    if os.path.isdir(api_runs_dir):
        return sorted(
            os.path.abspath(path)
            for path in glob.glob(os.path.join(api_runs_dir, "**", "*.csv"), recursive=True)
            if os.path.isfile(path)
        )
    return []


def _load_sim_rows(sim_csvs: Sequence[str]) -> Tuple[List[Dict[str, str]], List[str], List[str]]:
    """Concatenate simulated run rows. Returns (rows, files_used, columns_used)."""
    rows: List[Dict[str, str]] = []
    used_files: List[str] = []
    columns_used: List[str] = []
    wanted = [
        "anchor_latency_mean_s",
        "anchor_latency_p50_s",
        "anchor_latency_p95_s",
        "anchor_latency_p99_s",
    ]
    for path in sim_csvs:
        try:
            file_rows = read_csv_rows(path)
        except OSError as exc:
            print(f"[compare] WARNING: could not read {path}: {exc}", file=sys.stderr)
            continue
        if not file_rows:
            continue
        header = set(file_rows[0].keys())
        present = [column for column in wanted if column in header]
        if not present:
            print(
                f"[compare] NOTE: {path} has no anchor_latency_* columns; skipping.",
                file=sys.stderr,
            )
            continue
        used_files.append(path)
        rows.extend(file_rows)
        for column in present:
            if column not in columns_used:
                columns_used.append(column)
    return rows, used_files, columns_used


def build_sim_rows(sim_csvs: Sequence[str]) -> Tuple[List[Dict[str, str]], List[str], List[str]]:
    rows, used_files, columns_used = _load_sim_rows(sim_csvs)
    if not rows:
        return [], used_files, columns_used

    has_profile = "ledger_profile" in rows[0] and any(
        str(row.get("ledger_profile", "")).strip() for row in rows
    )
    groups: List[Tuple[str, List[Dict[str, str]]]] = []
    if has_profile:
        grouped: Dict[str, List[Dict[str, str]]] = {}
        for row in rows:
            profile = str(row.get("ledger_profile", "")).strip() or "unspecified"
            grouped.setdefault(profile, []).append(row)
        for profile in sorted(grouped):
            groups.append((f"ledger profile '{profile}'", grouped[profile]))
    else:
        groups.append(("all S1 runs", rows))

    output: List[Dict[str, str]] = []
    for group_label, group_rows in groups:
        means_s: List[float] = []
        p50s_s: List[float] = []
        p95s_s: List[float] = []
        p99s_s: List[float] = []
        for row in group_rows:
            value = to_float(row.get("anchor_latency_mean_s"))
            if value is not None:
                means_s.append(value)
            value = to_float(row.get("anchor_latency_p50_s"))
            if value is not None:
                p50s_s.append(value)
            value = to_float(row.get("anchor_latency_p95_s"))
            if value is not None:
                p95s_s.append(value)
            value = to_float(row.get("anchor_latency_p99_s"))
            if value is not None:
                p99s_s.append(value)

        n_runs = len(group_rows)
        mean_ms = 1000.0 * mean_or_none(means_s) if means_s else None
        # Aggregate per-run percentiles by their median across runs.
        p50_ms = 1000.0 * percentile(sorted(p50s_s), 50) if p50s_s else None
        p95_ms = 1000.0 * percentile(sorted(p95s_s), 50) if p95s_s else None
        p99_ms = 1000.0 * percentile(sorted(p99s_s), 50) if p99s_s else None

        missing_percentiles = [
            name
            for name, values in (("p95", p95s_s), ("p99", p99s_s))
            if not values
        ]
        notes = [
            "SIMULATED (SimPy ledger model, NOT measured on Fabric)",
            f"aggregated over {group_label}",
            f"rows={n_runs}",
            "mean_ms = 1000 * mean(anchor_latency_mean_s)",
            "p50_ms = 1000 * median(anchor_latency_p50_s across runs)",
        ]
        if p95s_s:
            notes.append("p95_ms = 1000 * median(anchor_latency_p95_s across runs)")
        if missing_percentiles:
            notes.append(
                "no usable anchor_latency_"
                + "/".join(missing_percentiles)
                + "_s values in the simulated runs"
            )
        notes.append("sources: " + ", ".join(os.path.relpath(p, REPO_ROOT) for p in used_files))

        output.append(
            {
                "source": SIM_SOURCE,
                "label": f"S1 simulated ledger ({group_label}): anchor_latency_* summary, "
                "SimPy model - NOT real Fabric",
                "n": str(n_runs),
                "mean_ms": fmt_ms(mean_ms),
                "p50_ms": fmt_ms(p50_ms),
                "p95_ms": fmt_ms(p95_ms),
                "p99_ms": fmt_ms(p99_ms),
                "notes": "; ".join(notes),
            }
        )
    return output, used_files, columns_used


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def print_table(rows: Sequence[Dict[str, str]]) -> None:
    headers = ["source", "label", "n", "mean_ms", "p50_ms", "p95_ms", "p99_ms"]
    widths = {
        column: max(len(column), *(len(str(row.get(column, ""))) for row in rows))
        if rows
        else len(column)
        for column in headers
    }
    # Cap label column width so the table stays readable in a terminal.
    widths["label"] = min(widths["label"], 58)

    def cell(value: str, width: int) -> str:
        text = str(value)
        if len(text) > width:
            text = text[: max(0, width - 3)] + "..."
        return text.ljust(width)

    header_line = " | ".join(cell(column, widths[column]) for column in headers)
    print(header_line)
    print("-+-".join("-" * widths[column] for column in headers))
    for row in rows:
        print(" | ".join(cell(row.get(column, ""), widths[column]) for column in headers))
    print()
    for row in rows:
        print(f"[{row['source']}] {row['notes']}")
    print()
    print(
        "Reminder: 'real_fabric_prototype' rows are measured on a small local Fabric test network;\n"
        "'simulated_simpy_ledger' rows come from the SimPy model and are NOT Fabric measurements."
    )


def write_comparison_csv(path: str, rows: Sequence[Dict[str, str]]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in OUTPUT_COLUMNS})


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare measured local-Fabric anchor commit latency with the SimPy simulated "
            "ledger's anchor_latency_* columns. Rows are clearly labelled real vs simulated."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--fabric-csv",
        default=DEFAULT_FABRIC_CSV,
        help="raw Fabric benchmark CSV produced by fabric/client/benchmark.js",
    )
    parser.add_argument(
        "--summary-json",
        default=DEFAULT_SUMMARY_JSON,
        help="optional Fabric benchmark summary JSON (adds config info to notes)",
    )
    parser.add_argument(
        "--sim-csv",
        action="append",
        default=None,
        help=(
            "simulated run CSV(s) or directory; may be given multiple times. "
            "Default: results/s1/runs.csv if present, otherwise results/api/runs/**/*.csv"
        ),
    )
    parser.add_argument(
        "--s1-runs",
        default=DEFAULT_S1_RUNS,
        help="default S1 runs CSV to look for",
    )
    parser.add_argument(
        "--api-runs-dir",
        default=DEFAULT_API_RUNS_DIR,
        help="fallback directory of simulated run CSVs",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT_CSV,
        help="output comparison CSV",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="print the table only; do not write the output CSV",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    try:
        fabric_row = build_fabric_row(args.fabric_csv, args.summary_json)
    except FileNotFoundError as exc:
        print(f"[compare] ERROR: {exc}", file=sys.stderr)
        return 1

    sim_csvs = discover_sim_csvs(args.sim_csv, args.s1_runs, args.api_runs_dir)
    sim_rows: List[Dict[str, str]] = []
    sim_files_used: List[str] = []
    sim_columns: List[str] = []
    if sim_csvs:
        sim_rows, sim_files_used, sim_columns = build_sim_rows(sim_csvs)
        if not sim_files_used:
            print(
                "[compare] NOTE: no simulated runs with anchor_latency_* columns found; "
                "writing Fabric row only.",
                file=sys.stderr,
            )
    else:
        print(
            "[compare] NOTE: no simulated S1/API runs CSV found "
            f"(looked for {os.path.relpath(args.s1_runs, REPO_ROOT)} and "
            f"{os.path.relpath(args.api_runs_dir, REPO_ROOT)}/**/*.csv); "
            "writing Fabric row only.",
            file=sys.stderr,
        )

    rows = [fabric_row] + sim_rows
    print_table(rows)

    if not args.no_write:
        try:
            write_comparison_csv(args.out, rows)
        except OSError as exc:
            print(f"[compare] ERROR: could not write {args.out}: {exc}", file=sys.stderr)
            return 1
        print(f"Saved comparison table to {args.out}")
        if sim_rows:
            print(
                "Simulated columns used: "
                + ", ".join(sim_columns)
                + " from "
                + ", ".join(os.path.relpath(p, REPO_ROOT) for p in sim_files_used)
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
