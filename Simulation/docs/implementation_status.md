# Implementation Status: Implemented vs Simulated vs Real

This table keeps an explicit boundary between mechanisms implemented in code,
mechanisms represented by a simulation model, and real Hyperledger Fabric
operations.

| Component | Status | Evidence / Location | Notes |
|---|---|---|---|
| Device key registration (Ed25519), canonical records, salts, counters | **Implemented (real crypto)** | `src/core/device.py` | Real Ed25519 key generation/signature; CPU time measured. |
| Merkle tree, inclusion proofs, root verification | **Implemented** | `src/core/merkle.py` | Domain-separated leaf/internal hashing. |
| Gateway signature/replay/timestamp validation, soft violation detection | **Implemented** | `src/core/gateway.py` | Real verification; burst/policy/counter-gap rules. |
| Gateway finite input queue, service rate, capacity, backpressure retries, SimPy worker | **Simulated** | `src/core/gateway.py`, `src/metrics/collector.py` | Real discrete-event SimPy queueing model of gateway capacity; not measured gateway hardware. |
| Batch sealing on size/time, Merkle anchoring, gateway signature | **Implemented** | `src/core/gateway.py` | Anchor transaction signed with real Ed25519. |
| Ledger commit latency, profiles, failures, retries, outage windows, time-varying congestion | **Simulated** | `src/core/ledger.py` | Not a deployed Fabric network. Profiles fast/normal/slow/congested. |
| Revocation, reputation (EWMA/sliding window/severity/adaptive τ), pending policies | **Implemented (simulated system logic)** | `src/core/gateway.py`, `src/scenarios/s2_revocation.py`, `src/scenarios/s3_combined.py` | Policy semantics executed in simulation; revocation is ledger state in the simulated ledger. |
| Off-chain store and tampering (payload/timestamp/counter/salt/device_id) | **Implemented (in-memory store)** | `src/core/offchain.py`, `src/attacks/injector.py` | Simulated attacker writes to in-memory store. |
| Auditor full re-audit, proof sampling, CPU/workload metrics | **Implemented** | `src/core/auditor.py` | Real recomputation of leaves/Merkle roots and Merkle inclusion proof verification. |
| Attack injector and ground-truth labels | **Implemented (simulation attack)** | `src/attacks/injector.py` | Labels independent from gateway/auditor logs. |
| S1/S2/S3 experiments, configs, quick/full runs | **Implemented** | `src/scenarios/`, `configs/` | SimPy simulation experiments. |
| Statistical analysis, figures, sensitivity script | **Implemented** | `analysis/analyze.py`, `analysis/sensitivity.py` | Bootstrap CIs, paired Wilcoxon, Cliff's delta, Holm. |
| FastAPI backend, Pydantic config validation, SQLite run metadata, SSE live sessions | **Implemented** | `backend/` | Live sessions drive the real SimPy engine in a backend thread; batch runs execute `python -m src.run` subprocesses. |
| React/TS frontend: scenario editor, React Flow live diagram, event log, metrics dashboard, comparison, export | **Implemented** | `frontend/` | Visualizes backend state only; no simulation logic in UI. |
| Fabric chaincode `anchor` (store/query Merkle roots, metadata, events) | **Real prototype code** | `fabric/chaincode/anchor/` | Requires Fabric network; offline mock unit tests included. |
| Fabric Gateway client + latency benchmark | **Real prototype code** | `fabric/client/` | Submits real transactions when pointed at `fabric-samples/test-network`; writes `results/fabric/fabric_benchmark.csv`. |
| Fabric deployment scripts / integration service | **Real prototype scaffold** | `fabric/scripts/`, `fabric/service/` | Docker + Fabric binaries required; cannot be live-tested in this environment (Docker unavailable). |
| Real Fabric integration validation on-chain | **Not executed here** | `fabric/README.md`, `docs/fabric_prototype.md` | Must be run on a machine with Docker + fabric-samples; do not present as executed. |
| Simulated-vs-Fabric comparison tool | **Implemented** | `fabric/compare_with_sim.py` | Compares measured Fabric latency CSV with simulated S1 latency metrics; labels sources. |
| Python adapter interface for simulated vs Fabric ledger | **Implemented interface** | `src/adapters/` + `fabric/service/` | `SimulatedAdapter` calls the simulated ledger model; `FabricAdapter` calls the real-Fabric integration service. SimPy scenarios keep using `SimulatedLedger` directly; Fabric is opt-in validation only. |

## What the UI does and does not do

The UI configures scenarios, starts/pauses/resumes/steps live SimPy sessions,
streams backend events and displays recorded batch outputs. It does not model
security or generate outcomes itself; every displayed number/event comes from
the Python engine or stored raw experiment CSVs.

## Scope rules

* The simulated ledger in `src/core/ledger.py` is never described as a deployed
  Hyperledger Fabric network.
* Fabric prototype results are stored separately under `results/fabric/` and
  clearly labeled as real local-network measurements.
* Quick-run outputs are illustrative; final claims require 30-seed runs.
