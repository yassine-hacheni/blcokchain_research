import { memo } from 'react';
import { Handle, Position, type NodeProps } from 'reactflow';
import type { LiveBatch, LiveDevice } from '../types';
import { fmtNum, fmtSec, shortHash } from '../utils';

// ------------------------------------------------------------- data types ---
export interface DevicesAggData {
  total: number;
  active: number;
  compromised: number;
  revoked: number;
  pulse: boolean;
  onInspect: (deviceId: string) => void;
  topDeviceIds: string[];
}

export interface DeviceNodeData {
  device: LiveDevice;
  now: number;
  pulse: boolean;
}

export interface QueueNodeData {
  queueLen: number;
  capacity: number | null;
  serviceRate: number | null;
  queueMax: number;
  overflows: number;
  dropped: number;
  queueingEnabled: boolean;
  pulse: boolean;
}

export interface VerifyNodeData {
  batchSize: number | null;
  intervalS: number | null;
  accepted: number;
  rejected: number;
  violations: number;
  retries: number;
  batchCount: number;
  pulse: boolean;
}

export interface PoolNodeData {
  total: number;
  pending: number;
  anchored: number;
  detected: number;
  tampered: number;
  failed: number;
  pulse: boolean;
}

export interface BatchNodeData {
  batch: LiveBatch;
  selected: boolean;
  pulse: boolean;
}

export interface LedgerNodeData {
  anchoredBatches: number;
  anchoredRecords: number;
  totalBatches: number;
  lastCommitLatency: number | null;
  ledgerProfile: string | null;
  pulse: boolean;
}

export interface AuditorNodeData {
  detections: number;
  tamperedRecords: number;
  audits: number;
  lastAudit: {
    trigger?: string;
    records?: number;
    batches?: number;
    detected?: boolean;
    cpu_ms?: number;
  } | null;
  pulse: boolean;
}

export interface AttackNodeData {
  compromised: number;
  revoked: number;
  tamperedRecords: number;
  detections: number;
  lastTamper: { field?: string; scenario?: string; device_id?: string; time?: number } | null;
  pulse: boolean;
}

function nodeClass(base: string, pulse: boolean): string {
  return `rf-node ${base}${pulse ? ' rf-pulse' : ''}`;
}

// ---------------------------------------------------------------- nodes -----
export const DevicesAggNode = memo(function DevicesAggNode({ data }: NodeProps<DevicesAggData>) {
  return (
    <div className={nodeClass('rf-devices', data.pulse)} title="Aggregate device counts from the live session snapshot">
      <Handle type="source" position={Position.Right} id="out" />
      <div className="rf-node-head">
        <span className="rf-node-icon">◉</span>
        <span className="rf-node-title">IoT Devices</span>
        <span className="rf-node-tag">{fmtNum(data.total, 0)}</span>
      </div>
      <div className="rf-counts">
        <div className="rf-count">
          <span className="rf-count-num">{fmtNum(data.active, 0)}</span>
          <span className="rf-count-lbl">active</span>
        </div>
        <div className="rf-count rf-count-amber">
          <span className="rf-count-num">{fmtNum(data.compromised, 0)}</span>
          <span className="rf-count-lbl">compromised</span>
        </div>
        <div className="rf-count rf-count-red">
          <span className="rf-count-num">{fmtNum(data.revoked, 0)}</span>
          <span className="rf-count-lbl">revoked</span>
        </div>
      </div>
      <div className="rf-node-foot">
        {data.topDeviceIds.length
          ? 'Click a highlighted device or use Records → device filter for details'
          : 'No compromised or revoked devices yet'}
      </div>
    </div>
  );
});

export const DeviceNode = memo(function DeviceNode({ data }: NodeProps<DeviceNodeData>) {
  const d = data.device;
  const revoked = d.status === 'Revoked';
  const compromised = !revoked && d.compromised_at !== null && d.compromised_at !== undefined && d.compromised_at <= data.now;
  const cls = revoked ? 'rf-device-revoked' : compromised ? 'rf-device-compromised' : 'rf-device-active';
  return (
    <div className={nodeClass(`rf-device ${cls}`, data.pulse)}>
      <Handle type="source" position={Position.Right} id="out" />
      <div className="rf-node-head">
        <span className="rf-node-icon">{revoked ? '⛔' : compromised ? '⚠' : '●'}</span>
        <span className="rf-node-title">Device {d.device_id}</span>
        <span className={`rf-status-dot ${revoked ? 'dot-red' : compromised ? 'dot-amber' : 'dot-green'}`} />
      </div>
      <div className="rf-kv-grid">
        <span>Status</span>
        <strong>{revoked ? 'Revoked' : compromised ? 'Compromised' : 'Active'}</strong>
        <span>Reputation</span>
        <strong>{fmtNum(d.reputation, 3)}</strong>
        <span>Emitted</span>
        <strong>
          {d.records_emitted} · acc {d.records_accepted} · rej {d.records_rejected}
        </strong>
      </div>
      <div className="rf-node-foot">
        {revoked
          ? `Revoked at ${fmtSec(d.revoked_at)}${d.revocation_reason ? ` (${d.revocation_reason})` : ''}`
          : compromised
            ? `Compromised at ${fmtSec(d.compromised_at)}`
            : 'Selected device'}
      </div>
    </div>
  );
});

export const QueueNode = memo(function QueueNode({ data }: NodeProps<QueueNodeData>) {
  const cap = data.capacity;
  const ratio = cap && cap > 0 ? Math.min(1, data.queueLen / cap) : 0;
  const full = !!cap && data.queueLen >= cap;
  return (
    <div className={nodeClass(`rf-queue${full ? ' rf-warn' : ''}`, data.pulse)} title="Gateway bounded input queue">
      <Handle type="target" position={Position.Left} id="in" />
      <Handle type="source" position={Position.Right} id="out" />
      <div className="rf-node-head">
        <span className="rf-node-icon">▤</span>
        <span className="rf-node-title">Gateway Input Queue</span>
        {full && <span className="rf-chip rf-chip-red">FULL</span>}
      </div>
      {data.queueingEnabled ? (
        <>
          <div className="rf-big-line">
            <span className="rf-big-num">{fmtNum(data.queueLen, 0)}</span>
            <span className="rf-big-of">/ {cap ?? '∞'} queued</span>
          </div>
          <div className="rf-bar">
            <div className={`rf-bar-fill${full ? ' rf-bar-red' : ''}`} style={{ width: `${Math.round(ratio * 100)}%` }} />
          </div>
        </>
      ) : (
        <div className="rf-node-foot">Queueing disabled in this config</div>
      )}
      <div className="rf-kv-grid">
        <span>Service rate</span>
        <strong>{data.serviceRate !== null ? `${fmtNum(data.serviceRate, 0)} rec/s` : '—'}</strong>
        <span>Queue max</span>
        <strong>{fmtNum(data.queueMax, 0)}</strong>
        <span>Dropped / overflow</span>
        <strong>
          {fmtNum(data.dropped, 0)} / {fmtNum(data.overflows, 0)}
        </strong>
      </div>
    </div>
  );
});

export const VerifyNode = memo(function VerifyNode({ data }: NodeProps<VerifyNodeData>) {
  return (
    <div className={nodeClass('rf-verify', data.pulse)} title="Gateway verification and batch sealing (simulated)">
      <Handle type="target" position={Position.Left} id="in" />
      <Handle type="source" position={Position.Right} id="out" />
      <div className="rf-node-head">
        <span className="rf-node-icon">✓</span>
        <span className="rf-node-title">Batch &amp; Verify</span>
      </div>
      <div className="rf-kv-grid">
        <span>Batch size</span>
        <strong>{data.batchSize ?? '—'}</strong>
        <span>Interval</span>
        <strong>{data.intervalS !== null ? fmtSec(data.intervalS, 1) : '—'}</strong>
        <span>Accepted</span>
        <strong className="txt-green">{fmtNum(data.accepted, 0)}</strong>
        <span>Rejected</span>
        <strong className="txt-orange">{fmtNum(data.rejected, 0)}</strong>
        <span>Violations</span>
        <strong>{fmtNum(data.violations, 0)}</strong>
        <span>Queue retries</span>
        <strong>{fmtNum(data.retries, 0)}</strong>
      </div>
      <div className="rf-node-foot">{fmtNum(data.batchCount, 0)} batch(es) sealed so far</div>
    </div>
  );
});

export const PoolNode = memo(function PoolNode({ data }: NodeProps<PoolNodeData>) {
  return (
    <div className={nodeClass('rf-pool', data.pulse)} title="Sealed batches (Merkle roots) awaiting or completed anchoring">
      <Handle type="target" position={Position.Left} id="in" />
      <Handle type="source" position={Position.Right} id="out" />
      <div className="rf-node-head">
        <span className="rf-node-icon">▦</span>
        <span className="rf-node-title">Batch / Anchor Pool</span>
        <span className="rf-node-tag">{fmtNum(data.total, 0)}</span>
      </div>
      <div className="rf-mini-counts">
        <span className="mc mc-blue">Pending {data.pending}</span>
        <span className="mc mc-green">Anchored {data.anchored}</span>
        <span className="mc mc-purple">Detected {data.detected}</span>
        <span className="mc mc-red">Tampered {data.tampered}</span>
        <span className="mc mc-slate">Failed {data.failed}</span>
      </div>
      <div className="rf-node-foot">Last {Math.min(8, data.total)} batches shown below · click a batch to inspect</div>
    </div>
  );
});

export const BatchNode = memo(function BatchNode({ data }: NodeProps<BatchNodeData>) {
  const b = data.batch;
  const cls =
    b.status === 'Anchored'
      ? 'rf-batch-anchored'
      : b.status === 'Detected'
        ? 'rf-batch-detected'
        : b.status === 'Tampered'
          ? 'rf-batch-tampered'
          : b.status === 'Failed'
            ? 'rf-batch-failed'
            : 'rf-batch-pending';
  return (
    <div className={nodeClass(`rf-batch ${cls}${data.selected ? ' rf-selected' : ''}`, data.pulse)}>
      <Handle type="target" position={Position.Left} id="in" />
      <div className="rf-batch-row">
        <span className="rf-batch-seq">#{b.seq}</span>
        <span className="rf-batch-size">{b.size} rec</span>
        <span className={`rf-chip rf-chip-${cls.replace('rf-batch-', '')}`}>{b.status}</span>
      </div>
      <div className="rf-batch-meta">
        <span className="mono">{shortHash(b.root_short || b.root, 14)}</span>
        <span>
          att {b.attempts}
          {b.failed_attempts ? ` (fail ${b.failed_attempts})` : ''}
        </span>
      </div>
    </div>
  );
});

export const LedgerNode = memo(function LedgerNode({ data }: NodeProps<LedgerNodeData>) {
  return (
    <div className={nodeClass('rf-ledger', data.pulse)} title="Simulated Hyperledger-Fabric-like ledger (simulation model)">
      <Handle type="target" position={Position.Left} id="in" />
      <Handle type="source" position={Position.Bottom} id="out" />
      <div className="rf-node-head">
        <span className="rf-node-icon">⛓</span>
        <span className="rf-node-title">Simulated Ledger</span>
      </div>
      <div className="rf-ledger-note">Fabric-like simulation model — not a live Fabric network</div>
      <div className="rf-kv-grid">
        <span>Anchored batches</span>
        <strong>{fmtNum(data.anchoredBatches, 0)}</strong>
        <span>Anchored records</span>
        <strong>{fmtNum(data.anchoredRecords, 0)}</strong>
        <span>Last commit latency</span>
        <strong>{data.lastCommitLatency !== null ? fmtSec(data.lastCommitLatency, 2) : '—'}</strong>
        <span>Ledger profile</span>
        <strong>{data.ledgerProfile ?? 'simulated (Fabric-like)'}</strong>
      </div>
    </div>
  );
});

export const AuditorNode = memo(function AuditorNode({ data }: NodeProps<AuditorNodeData>) {
  const a = data.lastAudit;
  return (
    <div className={nodeClass(`rf-auditor${data.detections > 0 ? ' rf-auditor-alert' : ''}`, data.pulse)} title="Auditor: verification of anchored batches and proofs">
      <Handle type="target" position={Position.Top} id="in" />
      <div className="rf-node-head">
        <span className="rf-node-icon">🔍</span>
        <span className="rf-node-title">Auditor</span>
      </div>
      <div className="rf-kv-grid">
        <span>Audit runs</span>
        <strong>{fmtNum(data.audits, 0)}</strong>
        <span>Detections</span>
        <strong className={data.detections > 0 ? 'txt-red' : ''}>{fmtNum(data.detections, 0)}</strong>
        <span>Tampered records</span>
        <strong className={data.tamperedRecords > 0 ? 'txt-red' : ''}>{fmtNum(data.tamperedRecords, 0)}</strong>
        <span>Last audit</span>
        <strong>{a ? `${a.trigger ?? '—'}${a.detected ? ' · DETECTED' : ' · clean'}` : 'no audit yet'}</strong>
        {a && (
          <>
            <span>Checked</span>
            <strong>
              {a.batches ?? 0} batch(es), {a.records ?? 0} rec
            </strong>
          </>
        )}
      </div>
    </div>
  );
});

export const AttackNode = memo(function AttackNode({ data }: NodeProps<AttackNodeData>) {
  const any = data.compromised > 0 || data.tamperedRecords > 0 || data.revoked > 0;
  return (
    <div className={nodeClass(`rf-attack${any ? ' rf-attack-on' : ''}`, data.pulse)} title="Attack / tampering injector state">
      <Handle type="source" position={Position.Top} id="toVerify" />
      <div className="rf-node-head">
        <span className="rf-node-icon">⚡</span>
        <span className="rf-node-title">Attacks &amp; Tampering</span>
      </div>
      <div className="rf-kv-grid">
        <span>Compromised devices</span>
        <strong>{fmtNum(data.compromised, 0)}</strong>
        <span>Tampered records</span>
        <strong className={data.tamperedRecords > 0 ? 'txt-red' : ''}>{fmtNum(data.tamperedRecords, 0)}</strong>
        <span>Detections</span>
        <strong>{fmtNum(data.detections, 0)}</strong>
        <span>Last tamper</span>
        <strong>
          {data.lastTamper
            ? `${data.lastTamper.scenario ?? 'tamper'}${data.lastTamper.field ? ` · ${data.lastTamper.field}` : ''}`
            : 'none injected yet'}
        </strong>
      </div>
      <div className="rf-node-foot">Red dashed flows show tampering and detection evidence</div>
    </div>
  );
});

export const nodeTypes = {
  devices: DevicesAggNode,
  device: DeviceNode,
  queue: QueueNode,
  verify: VerifyNode,
  pool: PoolNode,
  batch: BatchNode,
  ledger: LedgerNode,
  auditor: AuditorNode,
  attack: AttackNode,
};
