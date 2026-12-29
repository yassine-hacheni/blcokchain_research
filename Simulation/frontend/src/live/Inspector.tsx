import { useEffect, useState, type ReactNode } from 'react';
import { api, errorMessage } from '../api';
import { Badge } from '../components/Common';
import type {
  InspectorTarget,
  LiveBatch,
  LiveDevice,
  LiveDeviceDetail,
  LiveRecord,
  LiveSnapshot,
} from '../types';
import {
  batchStatusClass,
  fmtInt,
  fmtNum,
  fmtSec,
  recordStatusClass,
  shortHash,
  truncate,
} from '../utils';

interface Props {
  sessionId: string;
  target: InspectorTarget;
  /** Bumped whenever the parent refreshes the snapshot so open details stay current. */
  version: number;
  snapshot: LiveSnapshot | null;
  onClose: () => void;
  onInspect: (target: InspectorTarget) => void;
}

function Kv({ k, v, mono }: { k: string; v: ReactNode; mono?: boolean }) {
  return (
    <div className="kv-row">
      <span className="kv-k">{k}</span>
      <span className={`kv-v${mono ? ' mono break-all' : ''}`}>{v}</span>
    </div>
  );
}

function targetKeyOf(target: InspectorTarget): string {
  if (target.kind === 'record') return `record:${target.record?.leaf ?? ''}`;
  if (target.kind === 'batch') return `batch:${target.batch?.seq ?? ''}`;
  return `device:${target.device?.device_id ?? ''}`;
}

function initialData(target: InspectorTarget): LiveRecord | LiveBatch | LiveDevice | undefined {
  if (target.kind === 'record') return target.record;
  if (target.kind === 'batch') return target.batch;
  return target.device;
}

export function Inspector({ sessionId, target, version, snapshot, onClose, onInspect }: Props) {
  const key = targetKeyOf(target);
  const initial = initialData(target);
  const [fetched, setFetched] = useState<{ key: string; data: any } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    setLoading(true);
    const load = async () => {
      try {
        let res: any;
        if (target.kind === 'record' && target.record) {
          res = await api.getLiveRecord(sessionId, target.record.leaf);
        } else if (target.kind === 'batch' && target.batch) {
          res = await api.getLiveBatch(sessionId, target.batch.seq);
        } else if (target.kind === 'device' && target.device) {
          res = await api.getLiveDevice(sessionId, target.device.device_id);
        }
        if (!cancelled && res) setFetched({ key, data: res });
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, key, version]);

  const data: any = fetched && fetched.key === key ? fetched.data : initial;

  const openDevice = (deviceId: string) => {
    const found = snapshot?.devices.find((d) => d.device_id === deviceId);
    const stub: LiveDevice = found ?? {
      device_id: deviceId,
      status: 'active',
      reputation: 0,
      revoked_at: null,
      revocation_reason: null,
      compromised_at: null,
      records_emitted: 0,
      records_accepted: 0,
      records_rejected: 0,
    };
    onInspect({ kind: 'device', device: stub });
  };

  const openBatch = (seq: number) => {
    const found = snapshot?.batches.find((b) => b.seq === seq);
    const stub: LiveBatch = found ?? {
      seq,
      size: 0,
      root: '',
      root_short: '',
      sealed_at: 0,
      committed_at: null,
      committed: false,
      attempts: 0,
      failed_attempts: 0,
      status: 'Pending',
      leaves: [],
      proof_bytes: [],
      flagged_sources: [],
      detected_at: null,
    };
    onInspect({ kind: 'batch', batch: stub });
  };

  const openRecord = (leaf: string) => {
    const found =
      snapshot?.records.find((r) => r.leaf === leaf || r.leaf.startsWith(leaf)) ?? null;
    const stub: LiveRecord = found ?? {
      leaf,
      leaf_short: leaf.slice(0, 12),
      device_id: '—',
      counter: 0,
      timestamp: 0,
      payload: '',
      status: 'Pending',
      reason: '',
      violation: false,
      malicious: false,
      batch_seq: null,
      source_revoked: false,
      created_at: 0,
    };
    onInspect({ kind: 'record', record: stub });
  };

  const title =
    target.kind === 'record'
      ? `Record ${shortHash(target.record?.leaf ?? '', 14)}`
      : target.kind === 'batch'
        ? `Batch #${target.batch?.seq ?? '—'}`
        : `Device ${target.device?.device_id ?? '—'}`;

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="Inspector" data-testid="inspector">
        <header className="drawer-head">
          <div>
            <div className="drawer-eyebrow">
              Inspector · {target.kind}
              {loading ? ' · refreshing…' : ''}
            </div>
            <h3 className="drawer-title">{title}</h3>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close inspector">
            ✕
          </button>
        </header>
        <div className="drawer-body">
          {error && <div className="inline-error">{error}</div>}
          {!data && <div className="empty-state">No data available.</div>}

          {data && target.kind === 'record' && (
            <RecordDetails
              rec={data as LiveRecord}
              onOpenDevice={openDevice}
              onOpenBatch={openBatch}
            />
          )}
          {data && target.kind === 'batch' && (
            <BatchDetails batch={data as LiveBatch} onOpenRecord={openRecord} onOpenDevice={openDevice} />
          )}
          {data && target.kind === 'device' && (
            <DeviceDetails device={data as LiveDeviceDetail} onOpenRecord={openRecord} />
          )}
        </div>
      </aside>
    </>
  );
}

const RECORD_KNOWN_KEYS = new Set([
  'leaf',
  'leaf_short',
  'device_id',
  'counter',
  'timestamp',
  'payload',
  'status',
  'reason',
  'violation',
  'malicious',
  'batch_seq',
  'source_revoked',
  'created_at',
  'queued_at',
  'accepted_at',
  'anchored_at',
  'detected_at',
  'tampered_at',
  'tamper_field',
  'service_wait_s',
  'service_s',
]);

function RecordDetails({
  rec,
  onOpenDevice,
  onOpenBatch,
}: {
  rec: LiveRecord;
  onOpenDevice: (id: string) => void;
  onOpenBatch: (seq: number) => void;
}) {
  const extras = Object.keys(rec).filter((k) => !RECORD_KNOWN_KEYS.has(k));
  return (
    <div className="kv-table">
      <Kv k="Status" v={<Badge className={recordStatusClass(rec.status)}>{rec.status}</Badge>} />
      <Kv k="Leaf (hex)" v={rec.leaf} mono />
      <Kv
        k="Device"
        v={
          <button type="button" className="link-btn" onClick={() => onOpenDevice(rec.device_id)}>
            {rec.device_id}
          </button>
        }
      />
      <Kv k="Counter" v={fmtInt(rec.counter)} />
      <Kv k="Timestamp (record)" v={fmtNum(rec.timestamp, 3)} />
      <Kv k="Created at (sim)" v={fmtSec(rec.created_at, 3)} />
      <Kv k="Payload preview" v={<code className="payload-preview">{rec.payload || '—'}</code>} />
      <Kv k="Reason" v={rec.reason || '—'} />
      <Kv k="Violation" v={rec.violation ? 'yes' : 'no'} />
      <Kv k="Malicious" v={rec.malicious ? 'yes' : 'no'} />
      <Kv
        k="Batch"
        v={
          rec.batch_seq !== null && rec.batch_seq !== undefined ? (
            <button type="button" className="link-btn" onClick={() => onOpenBatch(Number(rec.batch_seq))}>
              #{rec.batch_seq}
            </button>
          ) : (
            '—'
          )
        }
      />
      <Kv k="Source revoked" v={rec.source_revoked ? 'yes' : 'no'} />
      {rec.queued_at !== undefined && rec.queued_at !== null && <Kv k="Queued at" v={fmtSec(rec.queued_at, 3)} />}
      {rec.service_wait_s !== undefined && <Kv k="Queue wait" v={fmtSec(rec.service_wait_s, 4)} />}
      {rec.service_s !== undefined && <Kv k="Service time" v={fmtSec(rec.service_s, 4)} />}
      {rec.accepted_at !== undefined && rec.accepted_at !== null && <Kv k="Accepted at" v={fmtSec(rec.accepted_at, 3)} />}
      {rec.anchored_at !== undefined && rec.anchored_at !== null && <Kv k="Anchored at" v={fmtSec(rec.anchored_at, 3)} />}
      {rec.tampered_at !== undefined && rec.tampered_at !== null && <Kv k="Tampered at" v={fmtSec(rec.tampered_at, 3)} />}
      {rec.tamper_field !== undefined && rec.tamper_field !== null && <Kv k="Tamper field" v={String(rec.tamper_field)} />}
      {rec.detected_at !== undefined && rec.detected_at !== null && <Kv k="Detected at" v={fmtSec(rec.detected_at, 3)} />}
      {extras.map((k) => (
        <Kv
          key={k}
          k={k}
          v={typeof rec[k] === 'object' && rec[k] !== null ? JSON.stringify(rec[k]) : String(rec[k] ?? '—')}
        />
      ))}
    </div>
  );
}

function BatchDetails({
  batch,
  onOpenRecord,
  onOpenDevice,
}: {
  batch: LiveBatch;
  onOpenRecord: (leaf: string) => void;
  onOpenDevice: (id: string) => void;
}) {
  const bytes = batch.proof_bytes || [];
  const leaves = batch.leaves || [];
  const known = new Set([
    'seq',
    'size',
    'root',
    'root_short',
    'sealed_at',
    'committed_at',
    'anchored_at',
    'detected_at',
    'committed',
    'attempts',
    'failed_attempts',
    'status',
    'leaves',
    'proof_bytes',
    'flagged_sources',
  ]);
  const extras = Object.keys(batch).filter((k) => !known.has(k));
  const byteStats = bytes.length
    ? `n=${bytes.length}, min=${fmtInt(Math.min(...bytes))}, max=${fmtInt(Math.max(...bytes))}, mean=${fmtNum(
        bytes.reduce((a, b) => a + b, 0) / bytes.length,
        1,
      )} B`
    : '—';
  return (
    <div className="kv-table">
      <Kv k="Seq" v={`#${batch.seq}`} />
      <Kv k="Status" v={<Badge className={batchStatusClass(batch.status)}>{batch.status}</Badge>} />
      <Kv k="Size" v={`${fmtInt(batch.size)} record(s)`} />
      <Kv k="Merkle root" v={batch.root || '—'} mono />
      <Kv k="Sealed at" v={fmtSec(batch.sealed_at, 3)} />
      <Kv k="Commit scheduled at" v={batch.committed_at !== null && batch.committed_at !== undefined ? fmtSec(batch.committed_at, 3) : '—'} />
      {batch.anchored_at !== undefined && batch.anchored_at !== null && <Kv k="Anchored at" v={fmtSec(batch.anchored_at, 3)} />}
      <Kv k="Submitted to ledger" v={batch.committed ? 'yes' : 'no'} />
      <Kv k="Attempts" v={`${fmtInt(batch.attempts)} (failed: ${fmtInt(batch.failed_attempts)})`} />
      <Kv k="Proof sizes" v={byteStats} />
      {batch.detected_at !== null && batch.detected_at !== undefined && <Kv k="Detected at" v={fmtSec(batch.detected_at, 3)} />}
      <Kv
        k="Flagged sources"
        v={
          (batch.flagged_sources || []).length ? (
            <span className="chip-row">
              {batch.flagged_sources.map((id) => (
                <button key={id} type="button" className="link-btn" onClick={() => onOpenDevice(id)}>
                  {id}
                </button>
              ))}
            </span>
          ) : (
            '—'
          )
        }
      />
      {extras.map((k) => (
        <Kv
          key={k}
          k={k}
          v={typeof batch[k] === 'object' && batch[k] !== null ? JSON.stringify(batch[k]) : String(batch[k] ?? '—')}
        />
      ))}
      <div className="drawer-section-title">Leaves ({leaves.length})</div>
      {leaves.length === 0 ? (
        <div className="empty-state">No leaves recorded for this batch.</div>
      ) : (
        <ul className="mini-list">
          {leaves.slice(0, 120).map((leaf, i) => (
            <li key={leaf}>
              <button type="button" className="link-btn mono" onClick={() => onOpenRecord(leaf)} title={leaf}>
                {i + 1}. {shortHash(leaf, 20)}
              </button>
            </li>
          ))}
          {leaves.length > 120 && <li className="muted">… and {leaves.length - 120} more</li>}
        </ul>
      )}
      {bytes.length > 0 && (
        <details className="details-block">
          <summary>Proof bytes per record ({bytes.length})</summary>
          <div className="mono small scroll-x">{bytes.slice(0, 200).join(', ')}{bytes.length > 200 ? ' …' : ''}</div>
        </details>
      )}
    </div>
  );
}

function DeviceDetails({
  device,
  onOpenRecord,
}: {
  device: LiveDeviceDetail;
  onOpenRecord: (leaf: string) => void;
}) {
  const records = device.records || [];
  const known = new Set([
    'device_id',
    'status',
    'reputation',
    'revoked_at',
    'revocation_reason',
    'compromised_at',
    'records_emitted',
    'records_accepted',
    'records_rejected',
    'records',
  ]);
  const extras = Object.keys(device).filter((k) => !known.has(k));
  return (
    <div className="kv-table">
      <Kv k="Device" v={device.device_id} />
      <Kv
        k="Status"
        v={
          <Badge className={device.status === 'Revoked' ? 'badge-red' : 'badge-green'}>{device.status}</Badge>
        }
      />
      <Kv k="Reputation" v={fmtNum(device.reputation, 4)} />
      <Kv k="Compromised at" v={device.compromised_at !== null && device.compromised_at !== undefined ? fmtSec(device.compromised_at, 2) : '—'} />
      <Kv k="Revoked at" v={device.revoked_at !== null && device.revoked_at !== undefined ? fmtSec(device.revoked_at, 2) : '—'} />
      <Kv k="Revocation reason" v={device.revocation_reason || '—'} />
      <Kv k="Records emitted" v={fmtInt(device.records_emitted)} />
      <Kv k="Records accepted" v={fmtInt(device.records_accepted)} />
      <Kv k="Records rejected" v={fmtInt(device.records_rejected)} />
      {extras.map((k) => {
        const val = (device as unknown as Record<string, unknown>)[k];
        return (
          <Kv
            key={k}
            k={k}
            v={typeof val === 'object' && val !== null ? JSON.stringify(val) : String(val ?? '—')}
          />
        );
      })}
      <div className="drawer-section-title">Recent records from this device ({records.length})</div>
      {records.length === 0 ? (
        <div className="empty-state">No records returned by the backend for this device.</div>
      ) : (
        <div className="mini-table-wrap">
          <table className="mini-table">
            <thead>
              <tr>
                <th>Leaf</th>
                <th>#</th>
                <th>Status</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {[...records].reverse().slice(0, 60).map((r) => (
                <tr key={r.leaf} onClick={() => onOpenRecord(r.leaf)} className="clickable">
                  <td className="mono">{r.leaf_short || shortHash(r.leaf, 10)}</td>
                  <td>{r.counter}</td>
                  <td>
                    <Badge className={recordStatusClass(r.status)}>{r.status}</Badge>
                  </td>
                  <td title={r.reason}>{truncate(r.reason || '—', 24)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
