# TrustChain-IoT --- Improvement Plan

## 1. Objectives

Strengthen the project in four areas:

1.  Improve the scientific quality and realism of the SimPy experiments.
2.  Validate blockchain integration with a small, real Hyperledger
    Fabric prototype.
3.  Build a user interface to configure and visualize scenarios.
4.  Build a dashboard to monitor, analyze, and compare metrics.

Keep a clear distinction between **implemented mechanisms**, **simulated
mechanisms**, and **operations executed on a real Fabric network**.

## 2. Improve S1 --- Anchoring and Tamper Detection

### 2.1 Expand tampering scenarios

Add the following cases:

-   **Historical tampering:** modify a record from a batch that has
    already been anchored.
-   **Pre-anchoring tampering:** modify an admitted record before its
    batch is anchored.
-   **Multiple-record tampering:** modify several records, possibly
    across multiple batches.
-   **Selective tampering:** modify selected records or fields.
-   **Repeated tampering:** perform modifications at different points
    during a run.

**Techniques and libraries:** SimPy for scheduling attacks; `hashlib`
for SHA-256; the existing Merkle-tree implementation; `pytest` for
integrity and regression tests.

### 2.2 Add gateway capacity and queueing

The current model should not assume unlimited gateway processing
capacity.

Implement: - A configurable gateway service rate. - A finite input
queue. - Queue waiting time and processing time. - Queue overflow and
record-drop behavior. - Backpressure or retry behavior. - Tests at
different offered traffic rates, for example 50, 100, 200, and 500
records/second.

**Techniques and libraries:** SimPy `Resource`, `Store`, or
`PriorityResource`; queueing theory (arrival rate, service rate,
utilization, waiting time); NumPy for analysis.

### 2.3 Improve the simulated ledger

Add configurable ledger conditions: - Fast, normal, slow, and congested
commit latency. - Temporary unavailability. - Failed transactions and
retries. - Time-varying commit latency.

**Techniques and libraries:** NumPy and SciPy (`scipy.stats`) for
distributions; SimPy events and processes; YAML or JSON configuration
files.

### 2.4 Improve auditing

Measure: - Tamper detection delay. - Audit execution time. - Number of
records and proofs checked. - Audit workload. - Detection rate.

Compare periodic full audits, verification after commit, random
sampling, and on-demand verification. Clearly distinguish commit time,
auditor polling time, and actual detection time.

## 3. Improve S2 --- Compromised Devices and Revocation

### 3.1 Add compromise scenarios

Extend the current single-device scenario with: - Multiple compromised
devices (e.g. 2%, 5%, and 10% of devices). - Intermittent malicious
behavior. - Gradual compromise. - Low-intensity violations. - Different
compromise start times. - Coordinated behavior across devices.

**Techniques and libraries:** SimPy processes; NumPy random generators;
configurable attack profiles.

### 3.2 Improve reputation evaluation

Evaluate: - Different EWMA smoothing factors and revocation
thresholds. - Violation severity weights. - Reputation recovery after
normal behavior resumes. - EWMA versus a sliding-window method. -
Adaptive thresholds, if they can be defined and evaluated objectively.

Keep the existing EWMA approach as a baseline.

### 3.3 Make revocation comparisons fair

The current periodic strategy can have zero false positives by
construction if benign devices are re-issued. This is not directly
comparable with reputation-based revocation.

Use the same ground-truth labels and comparable decision rules for all
strategies. Compare manual, periodic, and reputation-based revocation.

Report: - Compromise-to-revocation window. - Malicious records accepted
before revocation. - False-positive and false-negative rates, where
applicable. - Number of devices revoked. - Time to revocation.

Model manual intervention with normal, delayed, and missed responses.

## 4. Add S3 --- Combined Anchoring and Revocation

Create an experiment combining S1 and S2:

1.  Devices submit records to the gateway.
2.  One or more devices become compromised.
3.  Compromised devices emit malicious records.
4.  Some accepted records remain pending in a batch.
5.  The reputation mechanism detects suspicious behavior and revokes a
    device.
6.  Ledger commits may be delayed.
7.  The auditor checks anchored records.

Define and test what happens to records accepted before revocation but
not yet anchored. Possible policies are: - Anchor all previously
accepted records. - Reject pending records from the revoked device. -
Anchor them but mark their source as subsequently revoked.

Compare the policies instead of assuming one is correct.

## 5. Validate Blockchain Integration with Hyperledger Fabric

### 5.1 Recommended scope

Keep SimPy as the main environment for large-scale experiments. Add a
small local Fabric network to validate real transaction submission and
commitment.

The prototype should: - Run a local Fabric test network. - Submit a
Merkle root and batch metadata. - Store the anchor through chaincode. -
Query the committed anchor. - Verify the returned root against the
locally computed root.

Keep IoT payloads off-chain; store only Merkle roots and necessary
anchoring metadata on-chain.

### 5.2 Components and technologies

  -----------------------------------------------------------------------
  Component                           Purpose
  ----------------------------------- -----------------------------------
  Hyperledger Fabric test network     Local permissioned blockchain

  Fabric peers                        Maintain ledger copies and execute
                                      chaincode

  Ordering service                    Orders transactions into blocks

  Fabric CA                           Manages participant identities

  Chaincode (Go or                    Implements anchor submission and
  JavaScript/TypeScript)              query

  Fabric Gateway client               Submits and evaluates transactions

  Docker / Docker Compose             Runs the local network
  -----------------------------------------------------------------------

Use the supported Fabric Gateway client for the chosen language. Python
can remain the simulation language and communicate with a small
integration service if a suitable direct client is not used.

### 5.3 Measure

Collect submission-to-commit latency, successful and failed
transactions, throughput under tested loads, and behavior during any
tested service interruption. Compare these measurements with the
simulated ledger model. Do not present a small local test as a
large-scale performance benchmark.

## 6. Build a UI to Visualize Scenarios

The UI should let users configure, run, and understand experiments
without reading raw logs.

### 6.1 Scenario configuration

Allow configuration of: - Number of devices, simulation duration, and
warm-up period. - Record generation rate. - Batch size and anchoring
interval. - Gateway processing and queue capacity. - Ledger latency
profile and failure rate. - Attack type, target devices, and attack
timing. - Audit frequency and strategy. - Reputation parameters and
revocation strategy.

Provide default configurations for S1, S2, and S3.

### 6.2 Scenario visualization

Visualize the flow of records and events:

-   IoT devices generating records.
-   Records entering the gateway queue.
-   Verification and admission/rejection decisions.
-   Batch creation and Merkle-root generation.
-   Off-chain storage and ledger anchoring.
-   Attack and tampering events.
-   Auditor verification and detection.
-   Reputation changes and device revocation.

Use clear statuses: **Accepted, Rejected, Pending, Anchored, Tampered,
Detected, Revoked**.

Provide: - Start, pause, resume, and reset. - Step-by-step execution. -
Simulation-speed control. - Timestamped event log. - Inspection of a
device, batch, or record.

The UI must visualize state produced by the backend; it must not invent
simulation outcomes.

### 6.3 Suggested UI technologies

Recommended stack: - **React + TypeScript** for the frontend. - **React
Flow** for architecture and workflow visualization. - **Recharts** or
**Apache ECharts** for charts. - **WebSockets** or **Server-Sent Events
(SSE)** for live updates.

Angular is a reasonable alternative if the team prefers it. Choose one
frontend framework rather than combining alternatives.

## 7. Build a Metrics Dashboard

The dashboard should show experiment results and support comparison
between scenarios, seeds, and strategies.

### 7.1 S1 metrics

-   Offered and accepted records/second.
-   Gateway throughput.
-   End-to-end latency (P50, P95, P99).
-   Queue waiting time and queue length.
-   Number of anchored batches and average batch size.
-   Ledger commit latency.
-   Ledger storage cost per record or batch, with its calculation
    defined.
-   Tamper detection rate and detection delay.
-   Audit execution time and workload.

### 7.2 S2 metrics

-   Number of compromised and revoked devices.
-   Compromise-to-revocation window.
-   Malicious records accepted before revocation.
-   False-positive and false-negative rates, where applicable.
-   Accepted-record ratio.
-   Reputation score over time.
-   Revocations over time.

### 7.3 S3 metrics

-   Malicious records accepted before revocation.
-   Pending records at revocation time.
-   Pending records anchored, rejected, or marked afterward.
-   Ledger commit delay during attacks.
-   Time from compromise to detection and revocation.
-   Integrity verification results.

### 7.4 Dashboard features

-   Filters by experiment, seed, scenario, attack type, and strategy.
-   Side-by-side configuration comparison.
-   Time-series charts for latency, throughput, queue length, and
    reputation.
-   Bar charts for strategy comparisons.
-   Detailed run-result tables.
-   CSV and JSON export.
-   Access to the configuration used for each run.

**Libraries:** Recharts or Apache ECharts for frontend charts; Pandas
for aggregation; NumPy/SciPy for statistics; Plotly as an optional
exploratory visualization tool.

## 8. Backend and Data Architecture

Separate the application into four parts:

1.  **Simulation engine:** Python, SimPy, and TrustChain-IoT logic.
2.  **Blockchain adapter:** an interface supporting both the simulated
    ledger and the real Fabric prototype.
3.  **Backend API:** scenario configuration, run control, event
    streaming, and metrics.
4.  **Frontend:** scenario editor, live visualization, event log, and
    metrics dashboard.

Suggested backend technologies: - Python and SimPy. - **FastAPI** for
REST endpoints. - WebSockets or SSE for live events. - **Pydantic** for
validating scenario configurations. - Pandas and NumPy for result
processing. - SQLite or PostgreSQL for persistent experiment
configurations and results, if needed.

Keep the simulation engine independent from the API and UI so
experiments can also run in batch mode.

## 9. Experimental Methodology

For defensible results:

1.  Use at least **30 random seeds** for final experiments; increase
    this if confidence intervals remain wide.
2.  Use paired seeds when comparing strategies.
3.  Report means, standard deviations, confidence intervals, and effect
    sizes where relevant.
4.  Perform sensitivity analysis on important parameters.
5.  Test several device populations (e.g. 100, 500, and 1,000), where
    feasible.
6.  Include constant and bursty/time-varying traffic.
7.  Label quick-run results as illustrative, not final evidence.
8.  Document assumptions, distributions, parameters, and limitations.
9.  Ensure throughput accounts for gateway capacity and queueing.

**Libraries:** NumPy, SciPy, Pandas, Matplotlib or Plotly, and pytest.

## 10. Implementation Roadmap

### Phase 1 --- Strengthen the simulation

-   [x] Add finite gateway capacity and queueing.
-   [x] Add historical and multiple-record tampering.
-   [x] Improve ledger latency profiles and failure handling.
-   [x] Improve audit metrics and timestamp definitions.
-   [x] Add intermittent and multiple-device compromise.
-   [x] Make revocation comparisons fair.
-   [x] Run at least 30 seeds for final experiments.

### Phase 2 --- Build the UI and dashboard

-   [x] Define scenario configuration models.
-   [x] Implement the backend API.
-   [x] Implement start, pause, resume, and reset.
-   [x] Stream simulation events to the frontend.
-   [x] Build scenario visualization.
-   [x] Build S1, S2, and S3 metrics dashboards.
-   [x] Add filtering, comparison, and export.

### Phase 3 --- Fabric prototype

-   [ ] Set up a local Fabric test network. *(scaffold scripts provided;
    live Docker/Fabric run pending in this environment)*
-   [x] Implement chaincode to anchor and query Merkle roots.
-   [x] Connect through a Fabric Gateway client.
-   [ ] Submit and query real anchor transactions. *(code + CLI ready;
    requires a running Fabric network)*
-   [ ] Measure commit latency and transaction outcomes. *(benchmark code
    ready; live measurement pending a running Fabric network)*
-   [x] Compare real measurements with the simulated ledger model.
    *(comparison tool implemented; real side populated after live benchmark)*

### Phase 4 --- Combined evaluation

-   [x] Implement S3.
-   [x] Test revocation while records are pending.
-   [x] Evaluate multiple compromised devices and higher traffic.
-   [x] Run sensitivity analysis.
-   [x] Export final tables and charts.
-   [x] Update the report to distinguish implemented, simulated, and
    real Fabric components. *(see `docs/implementation_status.md`,
    `docs/methodology.md`, updated `README.md`; the separate
    `TrustChain-IoT_Technical_Report.docx` was not regenerated)*

## 11. Priority Order

  -----------------------------------------------------------------------
  Priority                Improvement             Why it matters
  ----------------------- ----------------------- -----------------------
  1                       Gateway queueing and    Makes throughput and
                          finite capacity         latency results more
                                                  realistic

  2                       Historical and          Strengthens integrity
                          multiple-record         evaluation
                          tampering               

  3                       Fair revocation         Makes S2 conclusions
                          comparison              more defensible

  4                       Intermittent and        Broadens the security
                          multiple-device attacks evaluation

  5                       UI scenario             Makes the system
                          visualization           understandable and
                                                  demonstrable

  6                       Metrics dashboard       Makes results easier to
                                                  analyze and compare

  7                       Small Fabric prototype  Validates real
                                                  blockchain integration

  8                       Combined S3 experiment  Evaluates interaction
                                                  between anchoring and
                                                  revocation
  -----------------------------------------------------------------------

## 12. Scope and Reporting Rules

-   Do not describe the current simulated ledger as a deployed
    Hyperledger Fabric network.
-   Keep SimPy as the main tool for controlled, repeatable, large-scale
    experiments.
-   Use Fabric as a separate integration validation unless a full
    deployment is explicitly required.
-   The UI visualizes and controls the system; it does not itself
    improve security.
-   Dashboard metrics must be traceable to raw experiment outputs.
-   Save each run's configuration, random seed, software version, and
    results for reproducibility.
-   Clearly label results from simulation and results from the real
    Fabric prototype.
