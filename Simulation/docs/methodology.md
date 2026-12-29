# Experimental Methodology

This document records the experimental design, assumptions, metric definitions
and statistical procedures used by the TrustChain-IoT simulation. It
complements the raw experiment configs in `configs/` and the analysis script
`analysis/analyze.py`.

## 1. Scope and labeling

The simulation uses a **discrete-event model** (SimPy) combined with **real
cryptography** (Ed25519 signatures, SHA-256 hashing, real Merkle trees and
inclusion proofs). The ledger is a **simulated ledger model**
(`src/core/ledger.py`) with configurable commit-latency distributions,
failure/retry behaviour, outage windows and time-varying congestion. It is
**not** a deployed Hyperledger Fabric network.

A separate, small real Hyperledger Fabric prototype lives in `fabric/` (see
`docs/fabric_prototype.md`) and is used only for integration validation and
latency comparison. Simulated results and Fabric measurements are always kept
in separate directories and labeled separately.

| Layer | Status | Location |
|---|---|---|
| Ed25519 registration/signatures, replay/timestamp checks | Implemented | `src/core/device.py`, `src/core/gateway.py` |
| Merkle tree, proofs, root verification | Implemented | `src/core/merkle.py` |
| Gateway batching, finite input queue, backpressure, reputation, revocation policies | Implemented | `src/core/gateway.py`, `src/metrics/collector.py` |
| Ledger commit latency, failures, outages, congestion, in-flight flags | Simulated | `src/core/ledger.py` |
| Off-chain hash-addressed store and tampering | Implemented (in-memory simulation) | `src/core/offchain.py` |
| Auditor (full re-audit, proof sampling, workload/CPU metrics) | Implemented | `src/core/auditor.py` |
| FastAPI backend, SSE live sessions, SQLite metadata | Implemented | `backend/` |
| React/TypeScript UI (React Flow + Recharts) | Implemented | `frontend/` |
| Hyperledger Fabric chaincode + Gateway benchmark | Real prototype scaffold (requires Docker + fabric-samples) | `fabric/` |

## 2. Reproducibility

* Each run is determined by `(config, seed)`.
* Strategies compared in S2/S3 share the same seeds and the same attack plan
  (compromised device selection and compromise times are drawn once per seed
  and applied to every strategy).
* RNG streams are independent per purpose/device (`derive_seed_int`): traffic,
  payloads, anomaly events, manual delays, ledger latency, tamper targets and
  audit sampling do not perturb each other.
* CPU-time columns (`sign_cpu_s`, `verify_cpu_s`, `merkle_cpu_s`,
  `audit_cpu_ms`, `cpu_per_record_ms`) are real wall-clock measurements and are
  therefore excluded from determinism assertions.
* Batch API runs store `config.yaml`, `config.json`, `metadata.json`
  (software version, Python/platform, seeds) and raw `runs.csv` under
  `results/api/runs/<run_id>/`.
* `--quick` runs (few seeds, short durations) are illustrative only and must
  not be reported as final evidence. Final experiments use 30 seeds per
  configuration (`--jobs` controls parallelism only).

## 3. Scenario designs

### S1 — batch size B × interval T (`src/scenarios/s1_batch_interval.py`)

* Batch is sealed when `pending >= B` or `T` seconds elapsed since the first
  pending record.
* Attacker tampering scenarios (`tamper.scenario`):
  * `pre_anchoring` (default): mutate a not-yet-anchored record;
  * `historical`: mutate an already-anchored record after its commit;
  * `multiple`: mutate several records in one event;
  * `selective`: mutate a chosen field (payload, timestamp, counter, salt,
    device_id) of a pending/anchored record;
  * `repeated`: several tamper events at different times.
* Tamper ground truth is recorded independently by the injector
  (`n_ground_truth_tamper_labels`, `n_tamper_events`, `n_tampered_records`).
* Audit strategies (`audit.strategy`, or sweep via `audit_strategies` in
  `configs/s1_audit_strategies.yaml`):
  * `hybrid` (default): verify-after-commit + periodic full re-audit;
  * `verify_after_commit`: full verification of each anchor at commit;
  * `periodic_full`: full re-audit of all committed anchors every `period_s`;
  * `random_sampling`: periodic proof-based sampling of a fraction of records;
  * `on_demand`: full audit at configured `on_demand_times_s`.
* Metrics include offered/accepted throughput, drops/overflows/retries, queue
  wait and length, end-to-end latency percentiles, anchor commit latency
  percentiles, failed anchors/retries/outage waits, audit workload (records and
  proofs checked, records/s, audit CPU), detection/delay and the S1-b baseline
  (database-only, detection rate 0% by construction).

### S1 queueing loads (`configs/s1_queue_loads.yaml`)

Offered traffic λ ∈ {50, 100, 200, 500} rec/s against a gateway with finite
service rate (150 rec/s), finite queue capacity (200) and backpressure retries.
Above capacity, accepted throughput saturates and records are dropped after
retries; below capacity no drops occur.

### S2 — revocation strategies (`src/scenarios/s2_revocation.py`)

* **Fair comparison**: all strategies consume the same observed violation
  stream (`gateway.on_violation`). Ground truth from the injector is used only
  for scoring.
* Strategies:
  * `manual`: operator reacts after a LogNormal delay (profiles supported:
    `normal`, `delayed`, `missed` with a miss probability; the final main
    config uses `normal` and `missed`) once observed alert severity
    in the last `alert_window_s` reaches `alert_threshold`;
  * `periodic`: at ticks every `P` seconds revokes devices whose observed
    alert severity during the preceding tick interval reaches the threshold;
  * `reputation`: EWMA `S_i(t) = α S_i(t-1) + (1-α)(1 - severity)` or sliding
    window mean; severity weights map violation kinds to [0,1]; quarantine when
    `S < τ` (fixed or fleet-adaptive threshold).
* Attack profiles: single device, multiple devices (`compromise_fraction`),
  intermittent (`intermittent_on_s`/`intermittent_off_s`), gradual
  (`gradual_ramp_s`), low intensity, and coordinated windows. Sub-scenarios:
  S2-a (high violations + one compromised device), S2-b (stealthy), S2-c
  (benign anomalies only), S2-d (mixed).
* Metrics: damage window `W = t_revoke − t_compromise` (median/IQR/p95 across
  multiple compromised devices reported with per-device and detected-only
  definitions), compromised/revoked counts, malicious accepted before
  revocation, FP rate (benign devices revoked), FN rate, accepted-record ratio,
  reputation recovery time after benign dips, queue metrics.
* Configs (all 30 seeds): `configs/s2_revocation.yaml` (main, 600 s runs,
  compromise times 120–300 s, manual normal/missed + periodic 60 s + EWMA
  α=0.9 τ=0.6), `configs/s2_attack_profiles.yaml` (multi-device/intermittent/
  gradual/low-intensity/coordinated, 450 s runs, compromise 100–220 s),
  `configs/s2_reputation.yaml` (EWMA vs sliding window, τ ∈ {0.6, 0.7}, fixed
  vs adaptive threshold, severity weights, recovery after benign anomalies;
  450 s runs). Other α/τ/manual-profile values remain available as config
  options and are covered by the unit tests.

### S3 — combined anchoring + revocation (`src/scenarios/s3_combined.py`)

Records flow through the gateway while compromised devices attack and the
ledger can be slow/congested/failing during the attack window. Auditing verifies
anchored records at the end of the run (integrity result).

Revocation policies when a device is revoked:
* `anchor_all`: previously accepted records remain anchored normally;
* `reject_pending`: the revoked device's records still in the open (not yet
  sealed) batch are removed before sealing;
* `anchor_mark_revoked`: records are still anchored, but the device is flagged
  as revoked on pending and already-sealed in-flight anchors.

"Pending at revocation" counts records accepted from the device that are not
yet part of a committed anchor at revocation time, split into open-batch and
in-flight components. Every pending record is classified at the end as
`pending_anchored`, `pending_rejected`, `pending_marked` or
`pending_failed_anchor`.

## 4. Metrics definitions (selected)

| Metric | Definition |
|---|---|
| `throughput_rec_s` | Accepted records recorded after warm-up divided by measured duration (bounded by gateway service rate when queueing enabled). |
| `latency_*_s` | End-to-end delay from offer/enqueue time to gateway acceptance finish (`SubmitResult` accepted time), including queue wait and service time. |
| `queue_wait_*` | Waiting time in the gateway input queue before service starts. |
| `queue_len_*` | Number of records in the finite gateway input queue (time-average mean, max). |
| `anchor_latency_*` | Commit latency `committed_at - sealed_at` of simulated ledger anchors (including retries/outage waits). |
| `n_failed_anchors` | Anchors whose simulated ledger commit exhausted retries. |
| `detection_delay_s` | First audit time at which tampering is detected minus first tamper event time (empty/NaN if never detected). |
| `audit_workload_records_per_s` | Records re-verified by audits divided by measured duration. |
| `damage_window_s` | Median over compromised devices of `t_revoke − t_compromise` (detected devices only; NaN when none detected). |
| `fp_rate` | Benign devices revoked / benign devices. |
| `pending_at_revocation` | Records accepted from a device that are not yet in a committed anchor when it is revoked. |

## 5. Statistical analysis (`analysis/analyze.py`)

For each experiment and group:
* n, mean, standard deviation, median, IQR (q25/q75), p95, and a bootstrap 95%
  confidence interval of the mean (deterministic RNG);
* paired comparisons by seed: Wilcoxon signed-rank test, median paired
  difference with bootstrap 95% CI, Cliff's delta effect size, Holm correction
  across comparison families (`results/stats_summary.csv`);
* summary tables in `results/s*_summary.csv` and figures in
  `results/figures/`.

Sensitivity analysis (`analysis/sensitivity.py`) runs S1/S3 under all simulated
ledger profiles (fast/normal/slow/congested) and writes raw results to
`results/sensitivity/runs.csv`; `analyze.py` summarises them to
`results/sensitivity_summary.csv` and `results/figures/sensitivity.png`.

## 6. Threats to validity and limitations

* Ledger latency is modeled, not measured, in S1–S3. Conclusions about the
  B/T trade-off are conditional on the latency model; sensitivity runs vary the
  profile, failures and outages. Real Fabric commit latency is measured only in
  the separate small prototype benchmark.
* Queueing uses a single-server FIFO gateway model with configurable service
  rate and finite queue; it abstracts CPU-level parallel verification and
  network ingress shaping.
* S1 tamper detection depends on the audit strategy; `verify_after_commit`
  alone cannot detect post-commit historical tampering, while hybrid/periodic
  audits can. This is an intentional result, not a bug.
* S2 fairness compels manual and periodic strategies to use the same alert
  signal; their results therefore reflect response delay/threshold rules, not
  an idealized always-correct operator.
* The Fabric prototype is a single-org local test-network scaffold and is not
  a large-scale performance benchmark.
