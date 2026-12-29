"""Optional per-run time-series trace capture (queue length, throughput,
reputation) for the dashboard. Enabled only when ``cfg['_trace_dir']`` is set
(e.g. API-triggered runs); batch CLI runs leave it unset and write only CSV.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


def _downsample_list(seq: list, max_points: int = 1000) -> list:
    if len(seq) <= max_points:
        return seq
    step = len(seq) / float(max_points)
    return [seq[min(len(seq) - 1, int(i * step))] for i in range(max_points)]


def throughput_series(accepted_times: list[float], bin_s: float = 1.0) -> list[list[float]]:
    if not accepted_times:
        return []
    bins: dict[int, int] = {}
    for t in accepted_times:
        b = int(float(t) // bin_s)
        bins[b] = bins.get(b, 0) + 1
    return [[float(b * bin_s), float(c / bin_s)] for b, c in sorted(bins.items())]


def reputation_series(history: dict[str, list[tuple[float, float]]], devices: list[str] | None = None,
                      max_points_per_device: int = 200) -> list[dict]:
    if not history:
        return []
    keys = devices if devices is not None else sorted(history.keys())
    out = []
    for dev in keys:
        hist = history.get(dev) or []
        if not hist:
            continue
        pts = _downsample_list([[float(t), float(s)] for t, s in hist], max_points_per_device)
        out.append({"device_id": dev, "points": pts})
    return out


def save_trace(
    cfg: dict,
    label: str,
    *,
    queue: list | None = None,
    throughput: list | None = None,
    reputation: list | None = None,
) -> Path | None:
    trace_dir = cfg.get("_trace_dir")
    if not trace_dir:
        return None
    d = Path(trace_dir)
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", label)[:80]
    h = hashlib.sha256(label.encode("utf-8")).hexdigest()[:10]
    path = d / f"{safe}_{h}.json"
    payload = {
        "label": label,
        "queue": _downsample_list([[float(t), int(v)] for t, v in (queue or [])], 1000),
        "throughput": _downsample_list(throughput or [], 1000),
        "reputation": reputation or [],
    }
    path.write_text(json.dumps(payload))
    return path
