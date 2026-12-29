"""FastAPI backend for TrustChain-IoT simulation, live visualization and metrics.

Endpoints
---------
* ``/api/configs/defaults/{scenario}`` — validated default configs (S1/S2/S3)
* ``/api/runs`` — submit/query reproducible batch experiments (subprocess)
* ``/api/experiments`` — raw CSV outputs of batch runs + dashboard summaries
* ``/api/live/sessions`` — interactive live SimPy sessions (start/pause/step/...)
* ``/api/live/sessions/{id}/stream`` — Server-Sent Events stream
* ``/api/compare`` / export endpoints — traceable comparisons and raw data

The API only drives the existing SimPy engine (``src/``) and reads its raw
outputs.  It never re-implements simulation logic.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Literal

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from backend.live import LIVE_MANAGER, LiveSession
from backend.models import ScenarioConfig, load_default_config
from backend.results import (
    compare_experiments,
    dashboard_summary,
    export_rows,
    get_filters,
    get_rows,
    get_run_results,
    list_experiments,
)
from backend.runner import MANAGER
from backend.store import RESULTS_DIR, RUNS_DIR, delete_run, get_run, list_runs, utc_now
from src import version as software_version

APP_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = APP_ROOT / "frontend" / "dist"

app = FastAPI(
    title="TrustChain-IoT Simulation API",
    version=software_version.__version__,
    description="Backend for reproducible SimPy experiments and dashboard visualization.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:4173", "http://127.0.0.1:4173",
        "http://localhost:8000", "http://127.0.0.1:8000",
    ],
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------- meta
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": software_version.PROJECT_NAME,
        "version": software_version.__version__,
        "time": utc_now(),
        "results_dir": str(RESULTS_DIR),
    }


@app.get("/api/configs/defaults/{scenario}")
def config_defaults(scenario: str) -> dict[str, Any]:
    try:
        cfg = load_default_config(scenario)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"scenario": scenario, "config": cfg}


class ValidateRequest(BaseModel):
    config: dict[str, Any]


@app.post("/api/configs/validate")
def config_validate(req: ValidateRequest) -> dict[str, Any]:
    try:
        model = ScenarioConfig.model_validate(req.config)
    except ValidationError as exc:
        return JSONResponse(status_code=422,
                            content={"valid": False, "errors": jsonable_encoder(exc.errors())})
    return {"valid": True, "config": model.model_dump(exclude_none=True)}


# --------------------------------------------------------------------- runs
class RunRequest(BaseModel):
    config: dict[str, Any]
    jobs: int = Field(default=1, ge=1, le=16)


@app.post("/api/runs", status_code=202)
def create_run(req: RunRequest) -> dict[str, Any]:
    try:
        return MANAGER.submit(req.config, jobs=req.jobs)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=jsonable_encoder(exc.errors())) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/runs")
def runs_list(scenario: str | None = None, status: str | None = None) -> dict[str, Any]:
    return {"runs": list_runs(scenario=scenario, status=status)}


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict[str, Any]:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    log_tail = None
    log_path = run.get("log_path")
    if log_path and Path(log_path).exists():
        lines = Path(log_path).read_text(errors="replace").splitlines()
        log_tail = "\n".join(lines[-40:])
    return {**run, "log_tail": log_tail}


@app.get("/api/runs/{run_id}/results")
def run_results(run_id: str) -> dict[str, Any]:
    res = get_run_results(run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="run not found")
    return res


@app.get("/api/runs/{run_id}/rows")
def run_rows(
    run_id: str,
    limit: int = Query(default=2000, ge=1, le=50000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    res = get_run_results(run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="run not found")
    rows = res.get("rows", [])
    return {"run_id": run_id, "total": len(rows), "columns": res.get("columns", []),
            "rows": rows[offset:offset + limit]}


@app.get("/api/runs/{run_id}/export")
def run_export(run_id: str, format: Literal["csv", "json"] = "csv") -> Response:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    csv_path = Path(run["results_csv"]) if run.get("results_csv") else RUNS_DIR / run_id / "runs.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="results not available yet")
    if format == "json":
        res = get_run_results(run_id) or {}
        return Response(
            content=json.dumps(res.get("rows", []), indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="run_{run_id}.json"'},
        )
    return Response(
        content=csv_path.read_bytes(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="run_{run_id}.csv"'},
    )


@app.post("/api/runs/{run_id}/cancel")
def run_cancel(run_id: str) -> dict[str, Any]:
    if get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="run not found")
    ok = MANAGER.cancel(run_id)
    return {"run_id": run_id, "cancelled": ok}


@app.delete("/api/runs/{run_id}")
def run_delete(run_id: str) -> dict[str, Any]:
    if not delete_run(run_id):
        raise HTTPException(status_code=404, detail="run not found")
    return {"deleted": True, "run_id": run_id}


# --------------------------------------------------------------- experiments
@app.get("/api/experiments")
def experiments() -> dict[str, Any]:
    return {
        "experiments": list_experiments(),
        "api_runs": len(list_runs(limit=1000)),
    }


@app.get("/api/experiments/{experiment}/filters")
def experiment_filters(experiment: str) -> dict[str, Any]:
    return get_filters(experiment)


@app.get("/api/experiments/{experiment}/rows")
def experiment_rows(
    experiment: str,
    seed: int | None = None,
    subscenario: str | None = None,
    attack_type: str | None = None,
    strategy: str | None = None,
    method: str | None = None,
    policy: str | None = None,
    tamper_scenario: str | None = None,
    audit_strategy: str | None = None,
    limit: int = Query(default=2000, ge=1, le=50000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return get_rows(
        experiment, seed=seed, subscenario=subscenario, attack_type=attack_type,
        strategy=strategy, method=method, policy=policy,
        tamper_scenario=tamper_scenario, audit_strategy=audit_strategy,
        limit=limit, offset=offset,
    )


@app.get("/api/experiments/{experiment}/summary")
def experiment_summary(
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
    return dashboard_summary(
        experiment, seed=seed, subscenario=subscenario, attack_type=attack_type,
        strategy=strategy, method=method, policy=policy,
        tamper_scenario=tamper_scenario, audit_strategy=audit_strategy,
    )


@app.get("/api/experiments/{experiment}/export")
def experiment_export(
    experiment: str,
    format: Literal["csv", "json"] = "csv",
    seed: int | None = None,
    subscenario: str | None = None,
    attack_type: str | None = None,
    strategy: str | None = None,
    method: str | None = None,
    policy: str | None = None,
    tamper_scenario: str | None = None,
    audit_strategy: str | None = None,
) -> Response:
    media_type, content = export_rows(
        experiment, fmt=format, seed=seed, subscenario=subscenario,
        attack_type=attack_type, strategy=strategy, method=method, policy=policy,
        tamper_scenario=tamper_scenario, audit_strategy=audit_strategy,
    )
    ext = "json" if format == "json" else "csv"
    return Response(
        content=content, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{experiment}_rows.{ext}"'},
    )


class CompareSpec(BaseModel):
    experiment: str
    seed: int | None = None
    subscenario: str | None = None
    attack_type: str | None = None
    strategy: str | None = None
    method: str | None = None
    policy: str | None = None
    tamper_scenario: str | None = None
    audit_strategy: str | None = None


class CompareRequest(BaseModel):
    specs: list[CompareSpec]


@app.post("/api/compare")
def compare(req: CompareRequest) -> dict[str, Any]:
    return compare_experiments([s.model_dump() for s in req.specs])


# --------------------------------------------------------------------- live
class LiveCreateRequest(BaseModel):
    config: dict[str, Any]
    autostart: bool = True


def _session(session_id: str) -> LiveSession:
    s = LIVE_MANAGER.get(session_id)
    if s is None:
        raise HTTPException(status_code=404, detail="live session not found")
    return s


@app.post("/api/live/sessions")
def live_create(req: LiveCreateRequest) -> dict[str, Any]:
    try:
        session = LIVE_MANAGER.create(req.config, autostart=req.autostart)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=jsonable_encoder(exc.errors())) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return session.snapshot()


@app.get("/api/live/sessions")
def live_list() -> dict[str, Any]:
    return {"sessions": LIVE_MANAGER.list()}


@app.get("/api/live/sessions/{session_id}")
def live_snapshot(session_id: str) -> dict[str, Any]:
    return _session(session_id).snapshot()


@app.get("/api/live/sessions/{session_id}/events")
def live_events(
    session_id: str,
    after: int = Query(default=-1, ge=-1),
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict[str, Any]:
    s = _session(session_id)
    with s.lock:
        events = list(s.events)
    if after < 0:
        # latest page by default
        start = max(0, len(events) - limit)
        chunk = events[start:]
    else:
        chunk = s.get_events(after=after, limit=limit)
    return {"session_id": session_id, "events": chunk, "last_index": s.event_seq - 1}


@app.get("/api/live/sessions/{session_id}/stream")
async def live_stream(session_id: str, after: int = Query(default=0, ge=0)) -> StreamingResponse:
    s = _session(session_id)

    async def gen():
        nonlocal after
        # initial snapshot + backlog
        snap = s.snapshot()
        yield f"event: snapshot\ndata: {json.dumps(snap, default=str)}\n\n"
        for ev in s.get_events(after=after, limit=1000):
            yield f"event: {ev['type']}\ndata: {json.dumps(ev, default=str)}\n\n"
            after = max(after, int(ev["index"]) + 1)
        while True:
            events = await asyncio.to_thread(s.wait_for_events, after, 0.5)
            if events:
                for ev in events:
                    yield f"event: {ev['type']}\ndata: {json.dumps(ev, default=str)}\n\n"
                    after = max(after, int(ev["index"]) + 1)
            else:
                yield ": keepalive\n\n"
            if s.status in ("finished", "error", "stopped"):
                snap = s.snapshot()
                yield f"event: snapshot\ndata: {json.dumps(snap, default=str)}\n\n"
                break
            await asyncio.sleep(0)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/live/sessions/{session_id}/timeseries")
def live_timeseries(session_id: str) -> dict[str, Any]:
    return _session(session_id).get_timeseries()


@app.get("/api/live/sessions/{session_id}/records")
def live_records(
    session_id: str,
    device_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return _session(session_id).get_records(
        device_id=device_id, status=status, limit=limit, offset=offset
    )


@app.get("/api/live/sessions/{session_id}/records/{leaf}")
def live_record(session_id: str, leaf: str) -> dict[str, Any]:
    rec = _session(session_id).get_record(leaf)
    if rec is None:
        raise HTTPException(status_code=404, detail="record not found")
    return rec


@app.get("/api/live/sessions/{session_id}/batches/{seq}")
def live_batch(session_id: str, seq: int) -> dict[str, Any]:
    b = _session(session_id).get_batch(seq)
    if b is None:
        raise HTTPException(status_code=404, detail="batch not found")
    return b


@app.get("/api/live/sessions/{session_id}/devices/{device_id}")
def live_device(session_id: str, device_id: str) -> dict[str, Any]:
    d = _session(session_id).get_device(device_id)
    if d is None:
        raise HTTPException(status_code=404, detail="device not found")
    return d


@app.post("/api/live/sessions/{session_id}/pause")
def live_pause(session_id: str) -> dict[str, Any]:
    s = _session(session_id)
    s.pause()
    return {"session_id": session_id, "status": s.status, "paused": s.paused, "time": float(s.env.now)}


@app.post("/api/live/sessions/{session_id}/resume")
def live_resume(session_id: str) -> dict[str, Any]:
    s = _session(session_id)
    s.resume()
    return {"session_id": session_id, "status": s.status, "paused": s.paused, "time": float(s.env.now)}


class StepRequest(BaseModel):
    n: int = Field(default=1, ge=1, le=1000)


@app.post("/api/live/sessions/{session_id}/step")
def live_step(session_id: str, req: StepRequest = Body(default=StepRequest())) -> dict[str, Any]:
    s = _session(session_id)
    s.step(req.n)
    return {"session_id": session_id, "status": s.status, "paused": s.paused, "time": float(s.env.now)}


class SpeedRequest(BaseModel):
    speed: float = Field(gt=0, le=10000)


@app.post("/api/live/sessions/{session_id}/speed")
def live_speed(session_id: str, req: SpeedRequest) -> dict[str, Any]:
    s = _session(session_id)
    return {"session_id": session_id, "speed": s.set_speed(req.speed)}


@app.post("/api/live/sessions/{session_id}/reset")
def live_reset(session_id: str) -> dict[str, Any]:
    s = _session(session_id)
    s.reset()
    return s.snapshot()


@app.delete("/api/live/sessions/{session_id}")
def live_delete(session_id: str) -> dict[str, Any]:
    ok = LIVE_MANAGER.remove(session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="live session not found")
    return {"deleted": True, "session_id": session_id}


# ------------------------------------------------------------------ frontend
if FRONTEND_DIST.exists():
    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="not found")
        file_path = FRONTEND_DIST / full_path
        if full_path and file_path.is_file():
            return FileResponse(file_path)
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="frontend build not found")


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run(
        "backend.app:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        reload=False,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
