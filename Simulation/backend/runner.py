"""Background batch-run manager for API-triggered experiments.

Each run is executed in an isolated subprocess (``python -m src.run``) so the
simulation engine remains independent from the API/UI and can also be used in
batch mode.  Every run persists its configuration, seeds, software versions,
raw CSV and metadata for reproducibility.
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from backend.models import ScenarioConfig
from backend.store import RUNS_DIR, create_run, init_db, update_run, utc_now
from src import version as software_version
from src.run import SCENARIOS

_ROOT = Path(__file__).resolve().parent.parent
_PROGRESS_RE = re.compile(r"\[(\d+)/(\d+)\]")


class RunManager:
    def __init__(self, max_workers: int = 2):
        init_db()
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="run")
        self._procs: dict[str, subprocess.Popen] = {}
        self._lock = threading.Lock()

    def submit(self, config: dict, jobs: int = 1) -> dict:
        model = ScenarioConfig.model_validate(config)
        cfg = model.to_engine_dict()
        scenario = cfg["scenario"]
        module = SCENARIOS[scenario]
        specs = module.build_specs(cfg, quick=False)
        total = len(specs)
        run_id = uuid.uuid4().hex[:12]
        run_dir = RUNS_DIR / run_id
        trace_dir = run_dir / "traces"
        run_dir.mkdir(parents=True, exist_ok=True)
        trace_dir.mkdir(parents=True, exist_ok=True)
        engine_cfg = dict(cfg)
        engine_cfg["_trace_dir"] = str(trace_dir)
        config_path = run_dir / "config.yaml"
        config_path.write_text(yaml.safe_dump(engine_cfg, sort_keys=False))
        metadata = {
            "run_id": run_id,
            "scenario": scenario,
            "software_version": software_version.__version__,
            "created_at": utc_now(),
            "python_version": sys.version,
            "platform": platform.platform(),
            "seeds": list(model.seeds),
            "total_specs": total,
            "config": cfg,
            "trace_dir": str(trace_dir),
        }
        (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2, default=str))
        (run_dir / "config.json").write_text(json.dumps(cfg, indent=2, default=str))
        log_path = run_dir / "run.log"
        create_run(
            run_id, scenario, cfg, list(model.seeds), total,
            software_version.__version__, str(log_path),
        )
        update_run(run_id, metadata_json=metadata)
        self._executor.submit(self._run_job, run_id, config_path, run_dir, int(jobs))
        return {"run_id": run_id, "status": "queued", "scenario": scenario,
                "total_runs": total, "config_path": str(config_path)}

    def _run_job(self, run_id: str, config_path: Path, run_dir: Path, jobs: int) -> None:
        log_path = run_dir / "run.log"
        update_run(run_id, status="running", started_at=utc_now())
        cmd = [
            sys.executable, "-m", "src.run",
            "--config", str(config_path),
            "--output", str(run_dir / "runs.csv"),
            "--jobs", str(max(1, jobs)),
        ]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        try:
            with open(log_path, "w") as logf:
                proc = subprocess.Popen(
                    cmd, cwd=str(_ROOT), stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, env=env, bufsize=1,
                )
                with self._lock:
                    self._procs[run_id] = proc
                total = None
                for line in proc.stdout:  # type: ignore[union-attr]
                    logf.write(line)
                    logf.flush()
                    m = _PROGRESS_RE.search(line)
                    if m:
                        done = int(m.group(1))
                        total = int(m.group(2))
                        progress = done / max(total, 1)
                        update_run(run_id, completed_runs=done, total_runs=total,
                                   progress=round(progress, 4))
                rc = proc.wait()
            with self._lock:
                self._procs.pop(run_id, None)
            if rc != 0:
                update_run(run_id, status="failed", finished_at=utc_now(),
                           error=f"engine exited with code {rc}; see run.log")
                return
            csv_path = run_dir / "runs.csv"
            df = pd.read_csv(csv_path)
            results_json = run_dir / "results.json"
            results_json.write_text(df.to_json(orient="records", date_format="iso"))
            update_run(
                run_id, status="completed", finished_at=utc_now(), progress=1.0,
                results_csv=str(csv_path), results_json=str(results_json),
                completed_runs=int(len(df)),
            )
        except Exception as exc:  # pragma: no cover - defensive
            with self._lock:
                self._procs.pop(run_id, None)
            update_run(run_id, status="failed", finished_at=utc_now(), error=str(exc))

    def cancel(self, run_id: str) -> bool:
        with self._lock:
            proc = self._procs.get(run_id)
        if proc is None:
            return False
        proc.terminate()
        update_run(run_id, status="cancelled", finished_at=utc_now())
        return True


MANAGER = RunManager(max_workers=2)
