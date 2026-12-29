"""TrustChain-IoT -- small FastAPI integration service for the Fabric prototype.

This service is a thin HTTP bridge between the (SimPy / Python) TrustChain-IoT
tooling and the *real* local Hyperledger Fabric prototype. It does not touch
any ledger directly: it invokes the Node.js Fabric Gateway CLI
(``fabric/client/cli.js``) as a subprocess and returns the JSON it prints.

Endpoints
---------
GET  /health          liveness + client configuration (does not call Fabric)
POST /anchor          submit a Merkle-root anchor to chaincode ``anchorBatch``
GET  /anchor/{seq}    query a committed anchor via chaincode ``getAnchor``

Environment
-----------
FABRIC_CLIENT_DIR     directory containing cli.js (default: ../client)
NODE_BIN              node executable (default: node)
FABRIC_CLI_TIMEOUT_S  subprocess timeout in seconds (default: 90)
HOST, PORT            bind address/port for ``python app.py`` (default 127.0.0.1:8100)
FABRIC_*              forwarded unchanged to the Node CLI (see fabric/README.md)

HTTP status mapping
-------------------
422  request validation failed (no subprocess launched)
404  anchor not found
409  anchor already exists (append-only; duplicates are rejected)
503  Fabric unavailable / client dependencies missing / node missing
504  CLI subprocess timed out
502  Fabric client returned an unexpected error

Run with:
    python3 fabric/service/app.py
    # or: uvicorn app:app --app-dir fabric/service --host 127.0.0.1 --port 8100

NOTE: this calls the REAL Fabric prototype. Results from this service are not
simulated ledger results and must be labelled separately in reports.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

SERVICE_DIR = Path(__file__).resolve().parent
DEFAULT_CLIENT_DIR = (SERVICE_DIR.parent / "client").resolve()

_SEQ_RE = re.compile(r"^[1-9][0-9]*$")
_ROOT_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class AnchorRequest(BaseModel):
    """Payload accepted by POST /anchor (mirrors AnchorContract.anchorBatch)."""

    seq: Union[int, str] = Field(..., description="positive integer batch sequence number")
    root_hex: str = Field(..., description="64 hex chars = 32-byte SHA-256 Merkle root")
    n_records: int = Field(..., description="number of records covered by the batch (>= 1)")
    sealed_at: Union[str, int, float] = Field(
        ..., description="seal timestamp (ISO-8601 string or epoch seconds)"
    )
    gateway_id: str = Field(..., description="identifier of the gateway that sealed the batch")
    gateway_signature_hex: Optional[str] = Field(
        None, description="optional hex-encoded gateway signature (stored as metadata)"
    )


# ---------------------------------------------------------------------------
# Configuration helpers (read env lazily so tests can override it)
# ---------------------------------------------------------------------------
def _client_dir() -> Path:
    raw = os.environ.get("FABRIC_CLIENT_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_CLIENT_DIR


def _node_bin() -> str:
    return os.environ.get("NODE_BIN", "node")


def _cli_timeout_s() -> float:
    raw = os.environ.get("FABRIC_CLI_TIMEOUT_S", "90")
    try:
        value = float(raw)
        if value <= 0 or not math.isfinite(value):
            raise ValueError
        return value
    except (TypeError, ValueError):
        return 90.0


# ---------------------------------------------------------------------------
# Validation (manual so the service works with Pydantic v1 and v2)
# ---------------------------------------------------------------------------
def _validate_seq(value: Any) -> str:
    if isinstance(value, bool):
        raise ValueError("seq must be a positive integer")
    if isinstance(value, int):
        if value < 1:
            raise ValueError("seq must be a positive integer")
        return str(value)
    text = str(value).strip()
    if not _SEQ_RE.match(text):
        raise ValueError("seq must be a positive integer string without leading zeros")
    return text


def _validate_anchor_request(req: AnchorRequest) -> Dict[str, Any]:
    errors: List[str] = []
    payload: Dict[str, Any] = {}

    try:
        payload["seq"] = _validate_seq(req.seq)
    except ValueError as exc:
        errors.append(str(exc))

    root_hex = req.root_hex if isinstance(req.root_hex, str) else ""
    if not _ROOT_RE.match(root_hex):
        errors.append("root_hex must be exactly 64 hexadecimal characters (32-byte SHA-256 Merkle root)")
    else:
        payload["root_hex"] = root_hex.lower()

    n_records = req.n_records
    if isinstance(n_records, bool) or not isinstance(n_records, int) or n_records < 1:
        errors.append("n_records must be an integer >= 1")
    else:
        payload["n_records"] = n_records

    sealed_raw = req.sealed_at
    if isinstance(sealed_raw, bool):
        errors.append("sealed_at must be a non-empty timestamp string")
    else:
        sealed_at = str(sealed_raw).strip()
        if not sealed_at or len(sealed_at) > 64 or _CONTROL_RE.search(sealed_at):
            errors.append("sealed_at must be a non-empty timestamp string of at most 64 printable characters")
        else:
            payload["sealed_at"] = sealed_at

    gateway_id = req.gateway_id.strip() if isinstance(req.gateway_id, str) else ""
    if not gateway_id or len(gateway_id) > 128 or _CONTROL_RE.search(gateway_id):
        errors.append("gateway_id must be a non-empty string of at most 128 printable characters")
    else:
        payload["gateway_id"] = gateway_id

    sig = req.gateway_signature_hex
    if sig is None or sig == "":
        payload["gateway_signature_hex"] = ""
    elif (
        not isinstance(sig, str)
        or len(sig) < 2
        or len(sig) > 4096
        or len(sig) % 2 != 0
        or not _HEX_RE.match(sig)
    ):
        errors.append("gateway_signature_hex must be an even-length hex string (or omitted/empty)")
    else:
        payload["gateway_signature_hex"] = sig.lower()

    if errors:
        raise HTTPException(
            status_code=422,
            detail={"error": "; ".join(errors), "kind": "validation", "errors": errors},
        )
    return payload


# ---------------------------------------------------------------------------
# Node CLI subprocess bridge
# ---------------------------------------------------------------------------
def _parse_json_error(stderr: str) -> Optional[Dict[str, Any]]:
    """cli.js writes a single JSON object to stderr on failure."""
    for line in reversed(stderr.splitlines()):
        text = line.strip()
        if not text.startswith("{"):
            continue
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _http_error(status_code: int, message: str, kind: str, **extra: Any) -> HTTPException:
    detail: Dict[str, Any] = {"error": message, "kind": kind}
    for key, value in extra.items():
        if value is not None:
            detail[key] = value
    return HTTPException(status_code=status_code, detail=detail)


async def _run_cli(cli_args: List[str]) -> Any:
    """Run ``node cli.js <cli_args>`` and return the parsed stdout JSON."""
    client_dir = _client_dir()
    cli_path = client_dir / "cli.js"
    node_bin = _node_bin()
    timeout_s = _cli_timeout_s()

    if not cli_path.is_file():
        raise _http_error(
            503,
            f"Fabric client CLI not found at {cli_path}. Check FABRIC_CLIENT_DIR.",
            "unavailable",
        )

    try:
        proc = await asyncio.create_subprocess_exec(
            node_bin,
            str(cli_path),
            *cli_args,
            cwd=str(client_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=os.environ.copy(),
        )
    except FileNotFoundError:
        raise _http_error(
            503,
            f"Node executable '{node_bin}' not found. Set NODE_BIN or install Node 18+.",
            "unavailable",
        )
    except OSError as exc:
        raise _http_error(503, f"Could not start Fabric CLI: {exc}", "unavailable")

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await proc.communicate()
        raise _http_error(
            504,
            f"Fabric CLI timed out after {timeout_s:g}s (Fabric may be unavailable or slow).",
            "timeout",
        )

    stdout = stdout_bytes.decode("utf-8", errors="replace").strip()
    stderr = stderr_bytes.decode("utf-8", errors="replace").strip()
    returncode = proc.returncode if proc.returncode is not None else -1

    if returncode != 0:
        err_obj = _parse_json_error(stderr) or {}
        message = str(err_obj.get("error") or stderr or stdout or f"Fabric CLI exited with code {returncode}")
        if len(message) > 2000:
            message = message[:2000] + "..."
        kind = str(err_obj.get("kind") or "error")
        tx_id = err_obj.get("tx_id")
        block_number = err_obj.get("block_number")

        if returncode == 3 or kind == "unavailable":
            status_code = 503
        elif returncode == 5 or kind == "not_found":
            status_code = 404
        elif returncode == 2 or kind == "usage":
            status_code = 400
        elif returncode == 4 or kind == "rejected":
            status_code = 409 if "already exists" in message.lower() else 422
        else:
            status_code = 502
        raise _http_error(status_code, message, kind, tx_id=tx_id, block_number=block_number)

    if not stdout:
        raise _http_error(502, "Fabric CLI produced no output.", "bad_response")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise _http_error(
            502,
            f"Fabric CLI returned invalid JSON: {exc}. Output starts with: {stdout[:200]!r}",
            "bad_response",
        )


def _validate_seq_path(seq: str) -> str:
    text = str(seq).strip()
    if not _SEQ_RE.match(text):
        raise _http_error(
            422,
            "seq path parameter must be a positive integer without leading zeros",
            "validation",
        )
    return text


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------
app = FastAPI(
    title="TrustChain-IoT Fabric Anchor Integration Service",
    version="1.0.0",
    description=(
        "Thin HTTP bridge to the REAL local Hyperledger Fabric prototype (anchor chaincode). "
        "This is not the SimPy simulated ledger."
    ),
)


@app.get("/health")
async def health() -> Dict[str, Any]:
    """Liveness check. Does not contact Fabric; see POST /anchor for that."""
    client_dir = _client_dir()
    cli_path = client_dir / "cli.js"
    return {
        "status": "ok",
        "service": "trustchain-fabric-anchor-service",
        "mode": "real_fabric_prototype",
        "client_dir": str(client_dir),
        "cli_path": str(cli_path),
        "cli_present": cli_path.is_file(),
        "node_bin": _node_bin(),
        "cli_timeout_s": _cli_timeout_s(),
        "channel": os.environ.get("FABRIC_CHANNEL", "mychannel"),
        "chaincode": os.environ.get("FABRIC_CHAINCODE", "anchor"),
        "peer_endpoint": os.environ.get("FABRIC_PEER_ENDPOINT", "localhost:7051"),
        "msp_id": os.environ.get("FABRIC_MSP_ID", "Org1MSP"),
        "note": "Liveness only; Fabric connectivity is exercised by POST /anchor or GET /anchor/{seq}.",
    }


@app.post("/anchor", status_code=201)
async def create_anchor(request: AnchorRequest) -> Dict[str, Any]:
    """Submit a batch Merkle root anchor to the real Fabric chaincode."""
    payload = _validate_anchor_request(request)
    args = [
        "submit",
        "--seq",
        payload["seq"],
        "--root",
        payload["root_hex"],
        "--n",
        str(payload["n_records"]),
        "--sealed-at",
        payload["sealed_at"],
        "--gateway-id",
        payload["gateway_id"],
    ]
    if payload["gateway_signature_hex"]:
        args.extend(["--sig", payload["gateway_signature_hex"]])
    record = await _run_cli(args)
    if not isinstance(record, dict):
        raise _http_error(502, "Fabric CLI returned an unexpected non-object anchor record.", "bad_response")
    return record


@app.get("/anchor/{seq}")
async def get_anchor(seq: str) -> Dict[str, Any]:
    """Query a committed anchor from the real Fabric chaincode."""
    seq_norm = _validate_seq_path(seq)
    record = await _run_cli(["query", "--seq", seq_norm])
    if not isinstance(record, dict):
        raise _http_error(502, "Fabric CLI returned an unexpected non-object anchor record.", "bad_response")
    return record


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8100"))
    uvicorn.run(app, host=host, port=port)
