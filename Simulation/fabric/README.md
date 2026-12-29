# Hyperledger Fabric Anchor Prototype (TrustChain-IoT)

This directory contains a **real, small Hyperledger Fabric prototype** used to
validate anchoring Merkle roots and batch metadata on a local
`fabric-samples/test-network` network. It implements Section 5 of
`TrustChain_IoT_Improvement_Plan.md`.

> ### Scope and honesty note (read first)
>
> - The main TrustChain-IoT simulator in `src/` uses a **simulated** SimPy ledger
>   (`src/core/ledger.py`). Nothing in `src/` talks to Fabric.
> - Everything in this `fabric/` directory is a **separate** integration
>   prototype that submits real transactions to a local Hyperledger Fabric test
>   network.
> - The simulated ledger must **not** be described as a deployed Fabric
>   network, and Fabric prototype results must **not** be presented as
>   simulator output. Keep them labelled separately in every table/figure.
> - This is a small local test network (single machine, Docker, default
>   `fabric-samples` test network, one client identity). It validates that
>   anchoring works end-to-end and gives indicative local latency/throughput.
>   It is **not** a large-scale performance benchmark, and its numbers are not
>   a calibration of the simulator.

## On-chain / off-chain split

The chaincode stores **only** the Merkle root and anchoring metadata. Raw IoT
payloads, per-record metadata, and Merkle proofs stay **off-chain**.

| Data | Where | Notes |
| --- | --- | --- |
| `seq` (batch sequence, positive integer string) | on-chain | world-state key `anchor:<seq>`, append-only |
| `rootHex` (64 hex chars = 32-byte SHA-256 Merkle root) | on-chain | normalised to lower case |
| `nRecords` (integer >= 1) | on-chain | number of records covered by the batch |
| `sealedAt` (ISO-8601 string or epoch, <= 64 chars) | on-chain | seal timestamp supplied by the gateway |
| `gatewayId` (<= 128 chars) | on-chain | identifier of the sealing gateway |
| `gatewaySignatureHex` (optional even-length hex) | on-chain | stored as metadata; **not verified on-chain** |
| `txId`, `timestamp` | on-chain | added by chaincode from `getTxID()` / `getTxTimestamp()` |
| raw payloads, Merkle proofs, per-record data | **off-chain** | never sent to chaincode |

The contract rejects an `anchorBatch` call if `anchor:<seq>` already exists
(no silent overwrites). Every successful anchor emits the chaincode event
`AnchorCommitted` whose payload is the stored JSON document.

## Directory layout

```text
fabric/
├── README.md
├── compare_with_sim.py              # real Fabric CSV vs simulated S1 runs
├── chaincode/
│   └── anchor/                      # JavaScript chaincode (fabric-contract-api)
│       ├── package.json
│       ├── index.js                 # AnchorContract, contracts: [AnchorContract]
│       └── test/anchorContract.test.js  # offline tests with in-memory stub
├── client/                          # Node.js Fabric Gateway client (ESM)
│   ├── package.json
│   ├── lib.js                       # connect, submit, query, helpers
│   ├── cli.js                       # submit / query CLI (used by service)
│   └── benchmark.js                 # submit-to-commit latency benchmark
├── scripts/
│   ├── deploy.sh                    # start test-network + deploy chaincode
│   └── run_benchmark.sh             # npm install (if needed) + benchmark
├── service/
│   ├── app.py                       # FastAPI bridge to cli.js (port 8100)
│   └── requirements.txt
└── docs/fabric_prototype.md         # short summary (in docs/)
```

Outputs written at runtime (not committed by this scaffold):

```text
results/fabric/fabric_benchmark.csv
results/fabric/fabric_benchmark_summary.json
results/fabric/comparison.csv
```

## Prerequisites

- **Docker Engine** (with Compose v2 plugin, or `docker-compose`) and a running
  Docker daemon. The `fabric-samples` test network needs several containers and
  images (roughly 4 GB+ RAM free is recommended).
- **Fabric 2.5.x binaries and samples**: `fabric-samples/test-network` plus
  `peer`, `configtxgen`, `osnadmin`, `orderer`, etc. on `PATH` or in
  `fabric-samples/bin` (the deploy script adds `fabric-samples/bin` to `PATH`).
- **Node.js 18.12+** (Node 20 LTS recommended) and `npm`. The client pins
  `@hyperledger/fabric-gateway` to `~1.7.x` because newer releases require
  Node 20.9+/22.12+.
- **Python 3.10+** for `compare_with_sim.py` (stdlib only; pandas is used if
  present) and the FastAPI service (`fastapi`, `uvicorn`, `pydantic`).
- `git`, `curl`, `openssl`, `bash`.

Example install of fabric-samples + Fabric binaries from the repository root
(see the official Fabric documentation for current versions):

```bash
curl -sSLO https://raw.githubusercontent.com/hyperledger/fabric/main/scripts/install-fabric.sh
chmod +x install-fabric.sh
./install-fabric.sh --fabric-version 2.5.17 docker binary samples
rm -f install-fabric.sh
# Result: ./fabric-samples/test-network and ./fabric-samples/bin/peer
```

`deploy.sh` and the Node client look for `fabric-samples` next to this
`fabric/` directory (`<repo>/fabric-samples`), and the client also accepts
`<repo>/fabric/fabric-samples`. Both always honour the explicit environment
overrides `FABRIC_SAMPLES_DIR` / `FABRIC_NETWORK_DIR`.

---

## 1. Start the network and deploy the chaincode

From the repository root:

```bash
bash fabric/scripts/deploy.sh
```

What it does:

1. Locates `fabric-samples/test-network` and checks Docker, Docker Compose,
   `peer`, and the chaincode sources.
2. If `peer0.org1.example.com` is not running, runs
   `./network.sh up createChannel -c mychannel -ca` (channel `mychannel`,
   Org1 + Org2, Fabric CA).
3. Deploys the JavaScript chaincode `anchor`:
   `./network.sh deployCC -ccn anchor -ccp fabric/chaincode/anchor -ccl javascript -c mychannel`.
4. If the chaincode is already committed (deploy fails with an "already
   committed/exists" message), it prints a warning and exits 0; use
   `--upgrade` to deploy a new version/sequence.

Options and overrides:

```bash
bash fabric/scripts/deploy.sh --help
CHANNEL_NAME=mychannel CC_NAME=anchor bash fabric/scripts/deploy.sh
FABRIC_NETWORK_DIR=/path/to/fabric-samples/test-network bash fabric/scripts/deploy.sh
# Redeploy after changing chaincode source:
CC_VERSION=1.1 CC_SEQUENCE=2 bash fabric/scripts/deploy.sh --upgrade
```

Useful lifecycle commands (run inside `fabric-samples/test-network`):

```bash
./network.sh down          # stop and remove containers/ledger
./network.sh up createChannel -c mychannel -ca
```

## 2. Run the chaincode unit tests offline (no Fabric/Docker)

```bash
cd fabric/chaincode/anchor
npm test
# equivalent: node --test test/anchorContract.test.js
```

`test/anchorContract.test.js` uses Node's built-in `node:test` runner and an
in-memory mock `ctx.stub` (`getState`, `putState`, `setEvent`, `getStateByRange`,
`getHistoryForKey`, `getTxID`, `getTxTimestamp`). It covers:

- storing an anchor and reading it back (`anchorBatch`, `getAnchor`,
  `anchorExists`, `AnchorCommitted` event payload, metadata-only document);
- duplicate-seq rejection without overwrite or extra event;
- invalid root/seq/nRecords/metadata/signature rejection;
- deterministic timestamp conversion from Long-like protobuf timestamps;
- `getAllAnchors` ordering and iterator closing, `getAnchorHistory`.

The tests do **not** require Fabric or network access. `index.js` falls back to
a tiny `Contract` base class when `fabric-contract-api` is not installed
(offline test mode only); inside a real peer the dependency from
`package.json` is installed and used. When deploying to Fabric, the chaincode
builder runs `npm install` for `fabric-contract-api`/`fabric-shim` in its
Node chaincode environment image (images must be available/pullable).

Syntax checks without any dependencies:

```bash
node --check fabric/chaincode/anchor/index.js
node --check fabric/client/lib.js
node --check fabric/client/cli.js
node --check fabric/client/benchmark.js
```

## 3. Node.js Fabric Gateway client

```bash
cd fabric/client
npm install
```

Defaults point at the Org1 `User1` identity and peer of `fabric-samples`:

| Env var | Default | Meaning |
| --- | --- | --- |
| `FABRIC_NETWORK_DIR` | `<repo>/fabric-samples/test-network` (or `<repo>/fabric/fabric-samples/test-network`) | test-network directory |
| `FABRIC_CHANNEL` | `mychannel` | channel name |
| `FABRIC_CHAINCODE` | `anchor` | chaincode name |
| `FABRIC_MSP_ID` | `Org1MSP` | client MSP id |
| `FABRIC_PEER_ENDPOINT` | `localhost:7051` | Org1 peer/gateway endpoint |
| `FABRIC_PEER_HOST` | `peer0.org1.example.com` | TLS server-name override |
| `FABRIC_PEER_TLS_CERT` | `<network>/organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/tls/ca.crt` | peer TLS CA cert |
| `FABRIC_CERT` | `.../users/User1@org1.example.com/msp/signcerts/User1@org1.example.com-cert.pem` | client certificate |
| `FABRIC_KEY` | `.../users/User1@org1.example.com/msp/keystore` | private key file **or** keystore directory |
| `FABRIC_USER` | `User1@org1.example.com` | org1 user name |
| `FABRIC_ORG_DOMAIN` | `org1.example.com` | org1 domain |
| `FABRIC_EVALUATE_TIMEOUT_MS` | `5000` | query deadline |
| `FABRIC_ENDORSE_TIMEOUT_MS` | `15000` | endorsement deadline |
| `FABRIC_SUBMIT_TIMEOUT_MS` | `5000` | submit deadline |
| `FABRIC_COMMIT_TIMEOUT_MS` | `60000` | commit-status wait deadline |

### CLI smoke test

```bash
ROOT=$(openssl rand -hex 32)
SIG=$(openssl rand -hex 64)   # optional demo signature (not verified on-chain)
node cli.js submit --seq 1 --root "$ROOT" --n 10 \
  --sealed-at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --gateway-id gw-org1-001 --sig "$SIG"
node cli.js query --seq 1
```

`submit` returns the stored anchor JSON plus the commit `blockNumber`; `query`
returns the stored anchor JSON. Confirm `rootHex` equals the Merkle root you
computed locally. Options: `--seq`, `--root`/`--root-hex`, `--n`/`--n-records`,
`--sealed-at`, `--gateway-id`, `--sig`/`--gateway-signature-hex`.

Exit codes (used by the FastAPI service): `0` ok, `2` usage, `3` Fabric
unavailable/timeout, `4` rejected (validation/duplicate), `5` anchor not found.
On failure a JSON error object `{ "error": ..., "kind": ... }` is printed to
stderr. `submitAnchor()` in `lib.js` uses `contract.submitAsync()` followed by
`getStatus()` — the explicit form of `submitTransaction()`'s commit wait that
also exposes `txId` and `blockNumber`.

Re-running `--seq 1` after a successful submit is rejected by design
(`Anchor already exists for seq 1`). Use a fresh sequence number per anchor.

## 4. FastAPI integration service (port 8100)

```bash
python3 -m pip install -r fabric/service/requirements.txt
python3 fabric/service/app.py
# or: uvicorn app:app --app-dir fabric/service --host 127.0.0.1 --port 8100
```

The service is a thin bridge: it spawns
`node fabric/client/cli.js submit|query ...` via `asyncio.create_subprocess_exec`,
parses stdout JSON, and returns it. `FABRIC_*` variables are forwarded to the
CLI. Extra env vars: `FABRIC_CLIENT_DIR` (default `fabric/client`),
`NODE_BIN` (default `node`), `FABRIC_CLI_TIMEOUT_S` (default `90`), `HOST`
(default `127.0.0.1`), `PORT` (default `8100`).

```bash
curl -s http://127.0.0.1:8100/health

ROOT=$(openssl rand -hex 32)
curl -s -X POST http://127.0.0.1:8100/anchor \
  -H 'Content-Type: application/json' \
  -d "{\"seq\": 1, \"root_hex\": \"$ROOT\", \"n_records\": 10,
       \"sealed_at\": \"2026-01-15T10:00:00Z\", \"gateway_id\": \"gw-org1-001\"}"

curl -s http://127.0.0.1:8100/anchor/1
```

`POST /anchor` accepts `{seq, root_hex, n_records, sealed_at, gateway_id,
gateway_signature_hex?}` and returns HTTP 201 with the anchor record. Validation
happens in the service (422) and again in chaincode. HTTP status mapping:
`404` anchor not found, `409` anchor already exists, `422` validation or
chaincode rejection, `503` Fabric unavailable / node or dependencies missing,
`504` CLI timeout, `502` unexpected client error. `/health` is a liveness check
and does not contact Fabric. This service talks to the **real** Fabric
prototype, not the simulated ledger.

## 5. Benchmark (real Fabric submission-to-commit latency)

```bash
bash fabric/scripts/run_benchmark.sh --n 50 --concurrency 1
# other examples:
bash fabric/scripts/run_benchmark.sh --n 100 --concurrency 1 --out-dir results/fabric/n100_c1
bash fabric/scripts/run_benchmark.sh --n 100 --concurrency 4 --out-dir results/fabric/n100_c4
node fabric/client/benchmark.js --help
```

`run_benchmark.sh` runs `npm install` in `fabric/client` if `node_modules` is
missing (set `FABRIC_SKIP_INSTALL=1` to skip) and forwards all arguments to
`benchmark.js`. The benchmark first runs an `anchorExists` evaluation as a
preflight connectivity/chaincode check, then submits `N` anchors with unique
sequence numbers (default `--seq-start` is the current epoch in ms, so reruns
do not collide; override with `--seq-start`).

Latency is measured from just before the Gateway submission call until the
transaction commit status is received successfully — i.e. **endorsement +
ordering + commit wait**, in milliseconds. Failed transactions are recorded
with `ok=false` and their error message, and excluded from latency statistics.

Outputs (defaults, relative to the repository root):

- `results/fabric/fabric_benchmark.csv` — raw rows:
  `seq, submit_time_iso, latency_ms, ok, error, tx_id, block_number, root_hex, n_records`
- `results/fabric/fabric_benchmark_summary.json` — config and software info
  (node version, OS, client package versions, channel, chaincode, timeouts,
  concurrency, outage settings) plus summary: `n`, `ok`, `failed`,
  `success_rate`, `latency_ms.{mean,p50,p95,p99,min,max}`, `elapsed_s`,
  `pause_wait_s`, `active_elapsed_s`, `throughput_tx_s` (successful commits per
  active second; excludes deliberate outage-test pauses),
  `attempted_throughput_tx_s`, and `phases` when `--outage-test` is used.

Options: `--n/--count`, `--concurrency`, `--seq-start`, `--n-records`,
`--gateway-id`, `--sig`, `--root-mode sha256|random`, `--run-id`, `--out`,
`--summary-out`, `--out-dir`, `--quiet`, `--skip-preflight`,
`--fail-on-error`, plus the outage options below. Progress lines go to stderr;
the final summary JSON is printed to stdout.

> A single local run with 50–100 transactions is an integration check with
> indicative latency numbers. Do not present it as a large-scale benchmark;
> run several repetitions and report the configuration and environment.

## 6. Interruption test (stop peer / orderer during part of the run)

`benchmark.js --outage-test` supports an operator-driven interruption test with
three phases: **normal → outage → recovery**.

```bash
FABRIC_COMMIT_TIMEOUT_MS=15000 bash fabric/scripts/run_benchmark.sh \
  --n 50 --outage-test --outage-after 20 --outage-count 10 \
  --outage-wait-ms 30000 --recovery-wait-ms 30000
```

1. The benchmark submits `--outage-after` anchors (default 40% of N).
2. It prints `=== OUTAGE TEST: stop Fabric now ===` and waits
   `--outage-wait-ms`. In another terminal stop a container, for example:
   `docker stop peer0.org1.example.com` (endorsement/submission fails with
   gRPC `UNAVAILABLE`) or `docker stop orderer.example.com` (ordering/commit
   waits fail or time out; failures may take up to the configured deadline).
3. It submits `--outage-count` anchors (default 20% of N) while Fabric is
   down; these are recorded as `ok=false` with the error message and are
   excluded from latency statistics.
4. It prints `=== OUTAGE TEST: restart Fabric now ===` and waits
   `--recovery-wait-ms`. Restart the container(s):
   `docker start peer0.org1.example.com` or `docker start orderer.example.com`.
5. It submits the remaining recovery anchors and writes the CSV/summary.
   `summary.phases` reports `{n, ok, failed}` per phase.

Tips:

- Set `FABRIC_COMMIT_TIMEOUT_MS` (and optionally `FABRIC_SUBMIT_TIMEOUT_MS`,
  `FABRIC_ENDORSE_TIMEOUT_MS`) lower for the outage run so failed commit waits
  do not block for the 60 s default. Changing timeouts alters failure latency
  only, not successful commit latency.
- If the peer's chaincode container needs to restart after `docker start`, wait
  a few seconds before the recovery phase; increase `--recovery-wait-ms` if
  needed.
- Manual alternative: run a normal benchmark in the background, stop
  `peer0.org1.example.com` or `orderer.example.com` mid-run, restart it after
  ~10–20 s, and inspect the per-row `ok`/`error` columns in
  `fabric_benchmark.csv`.

Expected observation: transactions during the outage fail (and are recorded),
transactions after Fabric recovers commit successfully. `--outage-test` exits
0 even if some rows failed; add `--fail-on-error` if you want a non-zero exit
when any row failed.

## 7. Compare measured Fabric latency with the simulated ledger

```bash
python3 fabric/compare_with_sim.py
# explicit inputs / custom output:
python3 fabric/compare_with_sim.py --fabric-csv results/fabric/fabric_benchmark.csv \
  --sim-csv results/s1/runs.csv --out results/fabric/comparison.csv
```

Reads `results/fabric/fabric_benchmark.csv` (plus the sibling summary JSON for
context notes) and simulated run CSV(s): `results/s1/runs.csv` if present,
otherwise CSVs under `results/api/runs/`, or paths given with `--sim-csv`.
It looks for simulated ledger columns `anchor_latency_mean_s`,
`anchor_latency_p50_s` (and `anchor_latency_p95_s` / `anchor_latency_p99_s`
if present). The current `results/s1/runs.csv` only has
`anchor_latency_mean_s` and `anchor_latency_p50_s`, so simulated p95/p99 cells
are left blank. The script prints the table and writes
`results/fabric/comparison.csv` with columns
`source, label, n, mean_ms, p50_ms, p95_ms, p99_ms, notes`:

- `real_fabric_prototype` row: mean/p50/p95/p99 computed from successful
  `latency_ms` rows of the measured Fabric run.
- `simulated_simpy_ledger` row(s): `mean_ms = 1000 * mean(anchor_latency_mean_s)`,
  `p50_ms = 1000 * median(anchor_latency_p50_s)` across simulated runs (grouped
  by `ledger_profile` if that column exists). Labelled **SIMULATED — NOT
  measured on Fabric**.

How to read the comparison:

- The simulator's ledger model lives in `src/core/ledger.py`
  (`LEDGER_PROFILES`: `fast` median 0.2 s / sigma 0.30; `normal` 0.8 s / 0.50;
  `slow` 3.0 s / 0.80, 2% failure; `congested` 6.0 s / 1.00, 15% failure) and
  is configured by the `ledger:` block in e.g.
  `configs/s1_batch_interval.yaml` (`profile: normal`, `median_s: 0.8`,
  `sigma: 0.5`, `failure_rate: 0.0`, plus unavailability windows/time-varying
  schedules when enabled). The simulated `anchor_latency_*_s` columns are
  samples from that parametric model.
- The real Fabric row is measured on one small local test network whose block
  cadence, orderer/peer resources, Docker/WSL overhead, endorsement policy and
  chaincode execution time determine its latency. Both happen to be in the
  sub-second-to-second range on typical laptops, but they are different
  quantities and must stay clearly labelled. Use the comparison to show that
  the simulated latency range is plausible alongside a real local prototype,
  **not** to claim the simulator was validated or calibrated by Fabric.

## 8. Reporting rules (from Section 12 of the improvement plan)

- Never describe the SimPy simulated ledger as a deployed Hyperledger Fabric
  network.
- Keep SimPy as the main tool for controlled, repeatable, large-scale
  experiments; Fabric is a separate integration validation.
- Label every table/figure row/column as simulated or real; the comparison
  script does this via its `source` column and notes.
- Record configuration, software versions and results for reproducibility (the
  benchmark summary JSON includes client config and software info; keep the
  Docker image tags / Fabric version alongside your results).
- Only Merkle roots and anchoring metadata are on-chain; payloads remain
  off-chain.

## 9. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `test-network not found` in `deploy.sh` | Clone/install fabric-samples to `<repo>/fabric-samples` or set `FABRIC_NETWORK_DIR` / `FABRIC_SAMPLES_DIR`. |
| `peer: command not found` | Install Fabric binaries and add `fabric-samples/bin` to `PATH`, or place them where the deploy script finds them. |
| `Container peer0.org1.example.com exists but is not running` | `cd fabric-samples/test-network && ./network.sh down`, then rerun `deploy.sh`. |
| Chaincode already committed | Expected on rerun; use `CC_VERSION=1.1 CC_SEQUENCE=2 bash fabric/scripts/deploy.sh --upgrade` after code changes. |
| `Cannot find package '@grpc/grpc-js'` / ERR_MODULE_NOT_FOUND | Run `npm install` in `fabric/client` (or let `run_benchmark.sh` do it). |
| `Private key not found at ...` / `Client certificate not found` | Check `FABRIC_NETWORK_DIR`, `FABRIC_CERT`, `FABRIC_KEY`; the default keystore directory holds one key file. |
| CLI exits 3 / HTTP 503 `UNAVAILABLE` | Fabric containers are down, chaincode not deployed, wrong channel/chaincode name, or wrong endpoint/TLS cert; check `docker ps` and `deploy.sh`. |
| TLS handshake / hostname errors | Ensure `FABRIC_PEER_TLS_CERT` is the peer's `tls/ca.crt` and `FABRIC_PEER_HOST` matches the peer certificate (default `peer0.org1.example.com`). |
| `Anchor already exists for seq ...` | Sequence numbers are immutable and unique; use a new `--seq` (benchmark default uses epoch-ms start). |
| Benchmark slow during outage test | Lower `FABRIC_COMMIT_TIMEOUT_MS` (e.g. 15000) for that run. |
| `npm install` fails for chaincode during deploy | The peer's chaincode builder needs network/image access; ensure Docker images can be pulled and npm registry reachable. |

## 10. Limitations of this prototype

- Single client identity (Org1 `User1`) and default endorsement policy of the
  test network; no multi-org client or load-balanced gateways.
- `gatewaySignatureHex` is stored but not verified on-chain; verification is
  left to an off-chain auditor.
- No private data collections, no encrypted state, no production TLS/mTLS
  client setup, no monitoring.
- Only `anchorBatch` writes state; there is no update/delete transaction
  (append-only by design).
- Latency/throughput numbers are local, single-machine, small-scale, and vary
  with Docker Desktop/WSL, CPU, disk, Fabric version, and orderer batching.
