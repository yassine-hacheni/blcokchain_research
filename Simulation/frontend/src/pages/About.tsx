import { Card } from '../components/Common';

const SCENARIOS: { name: string; where: string; description: string }[] = [
  {
    name: 'S1 — Statistical anchoring',
    where: 'Live tab (scenario S1) · batch outputs results/s1/runs.csv',
    description:
      'Batching (batch size B × interval T), gateway input queue with finite capacity and backpressure, a simulated Fabric-like ledger (fast / normal / slow / congested profiles, failure rate, retries, unavailable windows, time-varying degradation), tamper injection and audit strategies. Reports throughput, end-to-end and anchor latency, proof size, ledger bytes per record, CPU per record and detection delay.',
  },
  {
    name: 'S1 queueing — gateway capacity & load',
    where: 'Batch outputs results/s1_queue/runs.csv (configs/s1_queue_loads.yaml)',
    description:
      'Offered load levels (λ = 50, 100, 200, 500 rec/s) against a finite-capacity gateway (150 rec/s service rate, capped queue, limited retries). Reports drop rate, queue length and queueing wait alongside throughput.',
  },
  {
    name: 'S1 audit strategies',
    where: 'Batch outputs results/s1_audit/runs.csv (configs/s1_audit_strategies.yaml)',
    description:
      'Paired-seed comparison of hybrid, verify-after-commit, periodic full re-audit, random sampling and on-demand auditing: detection rate and delay versus audit workload and CPU cost.',
  },
  {
    name: 'S1 tamper scenarios',
    where: 'Batch outputs results/s1_tamper/runs.csv (configs/s1_tamper_scenarios.yaml)',
    description:
      'pre_anchoring, historical, multiple, selective and repeated tampering under identical batching and audit settings, compared by detection rate and detection delay.',
  },
  {
    name: 'S2 — Revocation strategies',
    where: 'Live tab (scenario S2) · batch outputs results/s2/runs.csv, results/s2_profiles/runs.csv, results/s2_reputation/runs.csv',
    description:
      'Damage window and false positives / false negatives of manual, periodic and reputation-based revocation under different attack subscenarios (s2a–s2d and extended profiles: multi-device, intermittent, gradual, low-intensity, coordinated). Reputation sweeps compare EWMA vs sliding window, smoothing α, threshold τ, fixed vs adaptive thresholds and manual response profiles.',
  },
  {
    name: 'S3 — Combined policies',
    where: 'Live tab (scenario S3) · batch outputs results/s3/runs.csv',
    description:
      'Anchoring and revocation combined under a degrading ledger during the attack window. Compares pending-record policies anchor_all, reject_pending and anchor_mark_revoked on pending outcomes (pending anchored / rejected / marked) and ledger commit latency during and outside the attack.',
  },
];

export function About() {
  return (
    <div className="about-page">
      <Card title="About this dashboard">
        <p>
          This single-page app is the visual front end of the <strong>TrustChain-IoT SimPy simulation</strong>. It
          talks only to the FastAPI backend under <code>/api</code> and renders backend state: live session
          snapshots and events, batch run artefacts, and the raw <code>results/&lt;experiment&gt;/runs.csv</code>{' '}
          files. It never generates simulation outcomes on its own.
        </p>
        <div className="callout callout-warn">
          <strong>Simulated ledger.</strong> Everything labelled “ledger”, “anchor” or “commit” in the Live
          Simulation tab is a <em>simulated Hyperledger-Fabric-like ledger</em> produced by the Python simulation
          model. It is <strong>not</strong> a deployed Hyperledger Fabric network, and no peers, orderers, CAs or
          channels are running behind this page.
        </div>
        <p>
          A separate, real Hyperledger Fabric prototype lives in the repository under <code>fabric/</code>{' '}
          (anchor chaincode, Node client/benchmark, deployment and benchmark scripts, and a comparison script
          against the simulator; see <code>docs/fabric_prototype.md</code>). It is independent of this dashboard:
          this UI does not start it, query it, or merge its measurements into the simulator charts. Any Fabric
          benchmark numbers must be read from that prototype’s own outputs.
        </p>
      </Card>

      <Card title="Implemented vs simulated vs real prototype">
        <div className="table-scroll">
          <table className="data-table about-table">
            <thead>
              <tr>
                <th>Layer</th>
                <th>Implemented for real in the Python engine</th>
                <th>Simulated with SimPy / models</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>
                  <strong>Cryptography &amp; data structures</strong>
                </td>
                <td>
                  SHA-256 leaf/record hashing with domain separation, Ed25519 device key generation and signatures,
                  Merkle tree construction and inclusion proofs, canonical anchor transactions, an off-chain store
                  and an auditor that recomputes leaves and proofs.
                </td>
                <td>Nothing here is faked: hashes, signatures and Merkle proofs are computed by the engine.</td>
              </tr>
              <tr>
                <td>
                  <strong>Gateway</strong>
                </td>
                <td>
                  Record validation logic (signature, replay, timestamp window, counter/policy checks), batch sealing
                  by size/interval, Merkle root computation.
                </td>
                <td>
                  Bounded input queue, service-rate-limited workers, backpressure/retries, queue overflows, batch
                  timers and sealing cadence.
                </td>
              </tr>
              <tr>
                <td>
                  <strong>Ledger / anchoring</strong>
                </td>
                <td>Anchor payload construction; anchor records kept in memory for audit verification.</td>
                <td>
                  Hyperledger-Fabric-like commit latency (log-normal profiles, failure rate, retries, unavailable
                  windows, time-varying degradation). No ordering service, endorsement or gossip network exists.
                </td>
              </tr>
              <tr>
                <td>
                  <strong>Devices, attacks, revocation</strong>
                </td>
                <td>Device key pairs, record counters, reputation update logic (EWMA / sliding window), policy decisions.</td>
                <td>
                  Poisson/bursty traffic generation, compromise timing, malicious violation probabilities, tamper
                  injection into stored records, manual operator delays and missed responses, periodic ticks.
                </td>
              </tr>
              <tr>
                <td>
                  <strong>Auditing</strong>
                </td>
                <td>Full and sampled verification of anchored batches, proofs and off-chain leaves; CPU-time proxy measurement.</td>
                <td>Scheduling of audits (after commit, periodic, on-demand).</td>
              </tr>
              <tr>
                <td>
                  <strong>Real Fabric prototype</strong>
                </td>
                <td colSpan={2}>
                  Separate code under <code>fabric/</code> (chaincode <code>fabric/chaincode/anchor</code>, client{' '}
                  <code>fabric/client</code>, scripts <code>fabric/scripts</code>,{' '}
                  <code>fabric/compare_with_sim.py</code>) targeting an actual Fabric network. Not connected to this
                  frontend and not required to run the simulator or this dashboard.
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Scenarios and experiments">
        <div className="scenario-cards">
          {SCENARIOS.map((s) => (
            <div className="scenario-card" key={s.name}>
              <h4>{s.name}</h4>
              <div className="scenario-where">{s.where}</div>
              <p>{s.description}</p>
            </div>
          ))}
        </div>
      </Card>

      <Card title="Reproducibility">
        <ul className="about-list">
          <li>
            <strong>Configurations.</strong> Batch experiments use the YAML files under <code>configs/</code> as the
            source of truth. The defaults served by <code>/api/configs/defaults/&#123;s1|s2|s3&#125;</code> come from
            those files, and every API-submitted batch run saves its effective config, seeds and engine version on
            the backend (<code>results/api/runs/&lt;run_id&gt;/config.yaml</code>, <code>metadata.json</code>).
          </li>
          <li>
            <strong>Seeds.</strong> The engine derives all random streams from explicit integer seeds. Live sessions
            show the seed actually used (from the config or the first seed of the seed list); batch runs list their
            full seed list.
          </li>
          <li>
            <strong>Raw outputs.</strong> Batch experiment metrics come from <code>results/&lt;experiment&gt;/runs.csv</code>{' '}
            (one row per config × seed). API batch runs write <code>runs.csv</code> plus metadata under{' '}
            <code>results/api/runs/</code>. Every dashboard view can be exported as CSV or JSON from the backend.
          </li>
          <li>
            <strong>Live sessions.</strong> Sessions use the same SimPy engine and seeded RNGs, are reproducible
            given the same config and seed, and live only in backend memory (a backend restart clears them).
          </li>
        </ul>
      </Card>

      <Card title="Metrics traceability">
        <ul className="about-list">
          <li>
            <strong>Live Simulation tab:</strong> KPI cards, device/batch/record tables and the architecture diagram
            are rendered from <code>GET /api/live/sessions/&#123;id&#125;</code>. Events come from the session’s SSE
            stream (<code>/stream</code>, with polling fallback on <code>/events</code>). Charts come from{' '}
            <code>/timeseries</code>. Inspector details come from the <code>/records/&#123;leaf&#125;</code>,{' '}
            <code>/batches/&#123;seq&#125;</code> and <code>/devices/&#123;id&#125;</code> endpoints.
          </li>
          <li>
            <strong>Batch Runs tab:</strong> run status, progress, metadata, log tail and rows come from{' '}
            <code>/api/runs</code>, <code>/api/runs/&#123;id&#125;</code> and{' '}
            <code>/api/runs/&#123;id&#125;/results</code>. The per-column mean/std/min/p95/max shown above the rows
            table is computed in the browser from those returned rows (sample std, ddof=1, p95 by nearest-rank).
          </li>
          <li>
            <strong>Metrics Dashboard tab:</strong> KPI cards, group tables, charts and the compare view consume{' '}
            <code>/api/experiments</code>, <code>/filters</code>, <code>/summary</code>, <code>/rows</code> and{' '}
            <code>/api/compare</code>; the backend performs the filtering and statistics over the raw CSV rows.
            Chart bars are group means and whiskers are the backend’s std; groups without a value are omitted.
          </li>
          <li>
            <strong>No client-side simulation:</strong> the frontend contains no traffic, queueing, ledger or attack
            logic. Empty states show zeros or “no data yet” until the backend reports values.
          </li>
        </ul>
      </Card>
    </div>
  );
}
