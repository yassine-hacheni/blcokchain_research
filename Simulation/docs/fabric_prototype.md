# Fabric Prototype Summary

This document summarises the Hyperledger Fabric integration validation
prototype added under `fabric/` (implementation of Section 5 of
`TrustChain_IoT_Improvement_Plan.md`). Full instructions are in
`fabric/README.md`.

## What is implemented

- **Chaincode** (`fabric/chaincode/anchor/`, JavaScript, `fabric-contract-api`):
  `AnchorContract` with `anchorBatch`, `getAnchor`, `anchorExists`,
  `getAllAnchors`, `getAnchorHistory`. Anchors are stored under
  `anchor:<seq>` and contain **only** the 32-byte SHA-256 Merkle root
  (`rootHex`, 64 hex chars) and anchoring metadata (`seq`, `nRecords`,
  `sealedAt`, `gatewayId`, optional `gatewaySignatureHex`, `txId`,
  `timestamp`). Duplicate/overwrite attempts and malformed inputs are rejected;
  a successful anchor emits the `AnchorCommitted` chaincode event. Raw IoT
  payloads and Merkle proofs stay off-chain.
- **Offline chaincode tests** (`fabric/chaincode/anchor/test/anchorContract.test.js`):
  Node built-in `node:test` with an in-memory mock `ctx.stub`; no Fabric,
  Docker, or network required (`npm test`).
- **Fabric Gateway client** (`fabric/client/`): `lib.js` connects to Org1 of
  `fabric-samples/test-network` with configurable `FABRIC_*` env vars and
  exposes `submitAnchor`, `queryAnchor`, `evaluateAnchor`, `disconnect` and
  helpers; `cli.js` provides `submit`/`query` JSON commands with distinct exit
  codes; `benchmark.js` measures submission-to-commit latency at configurable
  concurrency and writes raw CSV + summary JSON, with an optional
  `--outage-test` (normal/outage/recovery phases).
- **Scripts** (`fabric/scripts/`): `deploy.sh` starts the test network and
  deploys the `anchor` chaincode (idempotent-ish, `--upgrade` support);
  `run_benchmark.sh` installs client deps if needed and runs the benchmark.
- **Integration service** (`fabric/service/app.py`): FastAPI bridge (port 8100)
  with `POST /anchor`, `GET /anchor/{seq}`, `GET /health`, calling the Node CLI
  via subprocess and mapping Fabric unavailability to HTTP 503.
- **Comparison tool** (`fabric/compare_with_sim.py`): reads
  `results/fabric/fabric_benchmark.csv` and simulated S1 runs
  (`results/s1/runs.csv`, fallback `results/api/runs/*`) and writes
  `results/fabric/comparison.csv` with clearly labelled real vs simulated rows.

## Real vs simulated

| Part | Status | Where |
| --- | --- | --- |
| Hyperledger Fabric test network, chaincode, Gateway client, benchmark | **Real** (local Fabric prototype, not executed in this repo's environment without Docker/Fabric) | `fabric/chaincode/`, `fabric/client/`, `fabric/service/`, `results/fabric/` |
| SimPy ledger and S1/S2/S3 scenarios, `anchor_latency_*` columns | **Simulated** (parametric ledger model; not Fabric) | `src/core/ledger.py`, `src/scenarios/`, `configs/`, `results/s1/` |
| Chaincode unit tests | Offline mock stub (no Fabric runtime) | `fabric/chaincode/anchor/test/` |

The Python simulator remains the main tool for large-scale, repeatable
experiments and is unchanged by this prototype. The Fabric prototype is a
small local integration validation (single machine, default test network) and
is **not** a large-scale performance benchmark; its measured latency should be
reported separately from simulated results and not treated as a calibration of
the model.

## How to run (needs Docker + fabric-samples + Node 18+)

```bash
# 1. Start network + deploy chaincode (fabric-samples next to fabric/)
bash fabric/scripts/deploy.sh

# 2. Offline chaincode tests (no Fabric needed)
(cd fabric/chaincode/anchor && npm test)

# 3. CLI smoke test
(cd fabric/client && npm install)
ROOT=$(openssl rand -hex 32)
node fabric/client/cli.js submit --seq 1 --root "$ROOT" --n 10 \
  --sealed-at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --gateway-id gw-org1-001
node fabric/client/cli.js query --seq 1

# 4. Benchmark (writes results/fabric/fabric_benchmark.csv + _summary.json)
bash fabric/scripts/run_benchmark.sh --n 50 --concurrency 1

# 5. Optional interruption test
FABRIC_COMMIT_TIMEOUT_MS=15000 bash fabric/scripts/run_benchmark.sh \
  --n 50 --outage-test --outage-after 20 --outage-count 10

# 6. Compare with simulated ledger columns
python3 fabric/compare_with_sim.py

# 7. Optional FastAPI bridge
python3 -m pip install -r fabric/service/requirements.txt
python3 fabric/service/app.py   # http://127.0.0.1:8100
```

## Key files

- `fabric/chaincode/anchor/index.js`, `package.json`, `test/anchorContract.test.js`
- `fabric/client/lib.js`, `cli.js`, `benchmark.js`, `package.json`
- `fabric/scripts/deploy.sh`, `run_benchmark.sh`
- `fabric/service/app.py`, `requirements.txt`
- `fabric/compare_with_sim.py`
- `fabric/README.md` (detailed guide, env vars, interruption test, honesty notes)

## Caveats

- Docker/Fabric is not available in the development environment where this
  scaffold was authored, so the live-network steps were not executed here;
  static checks (`node --check`, offline chaincode tests, Python
  `py_compile`, CLI/benchmark help and argument handling, FastAPI bridge with a
  fake CLI) were run instead.
- The client pins `@hyperledger/fabric-gateway` to `~1.7.x` for Node 18/20
  compatibility (newer versions require Node 20.9+/22.12+).
- The optional gateway signature is stored as metadata and is not verified by
  the chaincode; verification is an off-chain auditor responsibility.
