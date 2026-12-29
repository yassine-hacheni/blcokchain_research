/**
 * Formatting, config-path and event-presentation helpers.
 * These helpers only transform values received from the backend.
 */
import type { LiveEvent, LiveSessionStatus } from './types';

// ------------------------------------------------------------- numbers ------
export function isFiniteNumber(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}

export function fmtNum(v: unknown, digits = 2): string {
  if (v === null || v === undefined || v === '') return '—';
  const n = typeof v === 'number' ? v : Number(v);
  if (!Number.isFinite(n)) return '—';
  if (Number.isInteger(n)) return n.toLocaleString('en-US');
  const abs = Math.abs(n);
  if (abs !== 0 && abs < 0.001) return n.toExponential(2);
  return n.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtInt(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—';
  const n = typeof v === 'number' ? v : Number(v);
  if (!Number.isFinite(n)) return '—';
  return Math.round(n).toLocaleString('en-US');
}

export function fmtSec(v: unknown, digits = 1): string {
  if (v === null || v === undefined || v === '') return '—';
  const n = typeof v === 'number' ? v : Number(v);
  if (!Number.isFinite(n)) return '—';
  return `${n.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })} s`;
}

export function fmtPct(v: unknown, digits = 1): string {
  if (v === null || v === undefined || v === '') return '—';
  const n = typeof v === 'number' ? v : Number(v);
  if (!Number.isFinite(n)) return '—';
  // Values coming from the simulator are already ratios in [0, 1].
  return `${(n * 100).toFixed(digits)}%`;
}

export function fmtMeanStd(mean: unknown, std: unknown, digits = 3): string {
  const m = typeof mean === 'number' && Number.isFinite(mean) ? mean : null;
  if (m === null) return '—';
  const s = typeof std === 'number' && Number.isFinite(std) ? std : null;
  const base = Math.abs(m) !== 0 && Math.abs(m) < 0.001 ? m.toExponential(2) : fmtNum(m, digits);
  if (s === null) return base;
  const sd = Math.abs(s) !== 0 && Math.abs(s) < 0.001 ? s.toExponential(2) : fmtNum(s, digits);
  return `${base} ± ${sd}`;
}

export function shortHash(hash: unknown, n = 12): string {
  if (typeof hash !== 'string' || !hash) return '—';
  return hash.length > n ? `${hash.slice(0, n)}…` : hash;
}

export function truncate(s: unknown, n = 60): string {
  if (typeof s !== 'string') return s === undefined || s === null ? '—' : String(s);
  return s.length > n ? `${s.slice(0, n)}…` : s;
}

export function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

// -------------------------------------------------------------- config ------
/** Read a nested value from a config object using a dotted path. */
export function getPath(obj: Record<string, any> | null | undefined, path: string): any {
  if (!obj) return undefined;
  let cur: any = obj;
  for (const part of path.split('.')) {
    if (cur === null || cur === undefined || typeof cur !== 'object') return undefined;
    cur = cur[part];
  }
  return cur;
}

/** Return a new object with the nested path set to value (creates intermediate objects). */
export function setPath<T extends Record<string, any>>(obj: T, path: string, value: any): T {
  const parts = path.split('.');
  const clone: any = Array.isArray(obj) ? [...obj] : { ...obj };
  let cur = clone;
  for (let i = 0; i < parts.length - 1; i += 1) {
    const key = parts[i];
    const next = cur[key];
    cur[key] = next && typeof next === 'object' && !Array.isArray(next) ? { ...next } : {};
    cur = cur[key];
  }
  const last = parts[parts.length - 1];
  if (value === undefined) delete cur[last];
  else cur[last] = value;
  return clone as T;
}

/** Parse a JSON textarea; returns either the value or an error message. */
export function parseJsonText(text: string): { ok: true; value: any } | { ok: false; error: string } {
  try {
    return { ok: true, value: JSON.parse(text) };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// -------------------------------------------------------------- metrics -----
const METRIC_LABELS: Record<string, string> = {
  throughput_rec_s: 'Throughput (rec/s)',
  offered_rate_rec_s: 'Offered rate (rec/s)',
  drop_rate: 'Drop rate (ratio)',
  latency_p50_s: 'Latency p50 (s)',
  latency_p95_s: 'Latency p95 (s)',
  latency_p99_s: 'Latency p99 (s)',
  queue_wait_mean_s: 'Queue wait mean (s)',
  queue_wait_p95_s: 'Queue wait p95 (s)',
  queue_len_mean: 'Queue length mean',
  queue_len_max: 'Queue length max',
  anchor_latency_p50_s: 'Anchor latency p50 (s)',
  anchor_latency_p95_s: 'Anchor latency p95 (s)',
  anchor_latency_mean_s: 'Anchor latency mean (s)',
  detection_rate: 'Detection rate (ratio)',
  detection_delay_s: 'Detection delay (s)',
  audit_records_checked: 'Audit records checked',
  audit_workload_records_per_s: 'Audit workload (rec/s)',
  audit_cpu_ms: 'Audit CPU (ms)',
  damage_window_s: 'Damage window (s)',
  malicious_accepted: 'Malicious records accepted',
  malicious_accepted_before_revocation: 'Malicious accepted before revocation',
  malicious_accepted_rate: 'Malicious acceptance rate',
  fp_rate: 'False positive rate',
  fn_rate: 'False negative rate',
  accepted_ratio: 'Accepted ratio',
  n_compromised_devices: 'Compromised devices',
  n_compromised_revoked: 'Compromised devices revoked',
  pending_at_revocation: 'Pending at revocation',
  pending_anchored: 'Pending anchored',
  pending_rejected: 'Pending rejected',
  pending_marked: 'Pending marked revoked',
  ledger_commit_latency_median_s: 'Ledger commit latency median (s)',
  ledger_commit_latency_during_attack_median_s: 'Ledger commit latency during attack median (s)',
  integrity_ok: 'Integrity OK',
  n_anchors: 'Anchors',
  ledger_bytes_per_record: 'Ledger bytes / record',
  cpu_per_record_ms: 'CPU per record (ms)',
  proof_size_mean_bytes: 'Proof size mean (bytes)',
  rejected_signature: 'Rejected (signature)',
  rejected_replay: 'Rejected (replay)',
  rejected_stale: 'Rejected (stale)',
  malicious_attempted: 'Malicious attempted',
  fp_devices: 'False-positive devices',
  n_accepted: 'Accepted records',
  n_submitted: 'Submitted records',
  detected: 'Tamper detected (0/1)',
  n_devices: 'Devices',
};

const UNIT_SUFFIXES: [RegExp, string][] = [
  [/_rec_s$/, ' (rec/s)'],
  [/_per_s$/, ' (1/s)'],
  [/_bytes$/, ' (bytes)'],
  [/_bytes_per_record$/, ' (bytes/record)'],
  [/_cpu_ms$/, ' (ms)'],
  [/_ms$/, ' (ms)'],
  [/_s$/, ' (s)'],
  [/_rate$/, ' (ratio)'],
];

export function metricLabel(col: string): string {
  if (METRIC_LABELS[col]) return METRIC_LABELS[col];
  let suffix = '';
  let base = col;
  for (const [re, unit] of UNIT_SUFFIXES) {
    if (re.test(base)) {
      suffix = unit;
      base = base.replace(re, '');
      break;
    }
  }
  const words = base
    .split('_')
    .filter(Boolean)
    .map((w) => (w.length <= 3 && w === w.toLowerCase() ? w : w.charAt(0).toUpperCase() + w.slice(1)));
  return `${words.join(' ')}${suffix}`;
}

export function columnLabel(col: string): string {
  return col
    .split('_')
    .map((w) => (w ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(' ');
}

// ------------------------------------------------------------- live ---------
export const LIVE_EVENT_TYPES: string[] = [
  'record_generated',
  'record_enqueued',
  'record_dequeued',
  'record_processed',
  'record_accepted',
  'record_rejected',
  'queue_overflow',
  'record_dropped',
  'batch_sealed',
  'anchor_committed',
  'tamper_injected',
  'tamper_detected',
  'audit_completed',
  'device_compromised',
  'device_revoked',
  'pending_records_rejected',
  'revocation_policy_applied',
  'reputation_update',
  'manual_alert',
  'manual_response_missed',
  'malicious_record_emitted',
  'simulation_finished',
  'simulation_error',
];

export const TERMINAL_SESSION_STATUSES: LiveSessionStatus[] = ['finished', 'error', 'stopped'];

export function isTerminalStatus(status: string | null | undefined): boolean {
  return !!status && TERMINAL_SESSION_STATUSES.includes(status as LiveSessionStatus);
}

export const LIVE_SPEED_PRESETS = [0.5, 1, 2, 5, 10, 20, 50, 100, 200, 300, 500];

export function nearestSpeedIndex(speed: number | null | undefined): number {
  const s = typeof speed === 'number' && Number.isFinite(speed) && speed > 0 ? speed : 5;
  let best = 0;
  let bestDist = Infinity;
  LIVE_SPEED_PRESETS.forEach((p, i) => {
    const d = Math.abs(Math.log(p / s));
    if (d < bestDist) {
      bestDist = d;
      best = i;
    }
  });
  return best;
}

export function fmtSpeed(speed: number | null | undefined): string {
  if (speed === null || speed === undefined || !Number.isFinite(speed)) return '—';
  const rounded = Math.round(speed * 10) / 10;
  return `${rounded}×`;
}

/** Event type → badge class (category colour). */
export function eventClass(type: string): string {
  switch (type) {
    case 'record_generated':
      return 'ev-slate';
    case 'record_enqueued':
      return 'ev-blue';
    case 'record_dequeued':
      return 'ev-cyan';
    case 'record_processed':
      return 'ev-indigo';
    case 'record_accepted':
      return 'ev-green';
    case 'record_rejected':
      return 'ev-orange';
    case 'queue_overflow':
    case 'record_dropped':
      return 'ev-red';
    case 'batch_sealed':
      return 'ev-indigo';
    case 'anchor_committed':
      return 'ev-purple';
    case 'tamper_injected':
      return 'ev-red';
    case 'tamper_detected':
      return 'ev-pink';
    case 'audit_completed':
      return 'ev-teal';
    case 'device_compromised':
    case 'malicious_record_emitted':
      return 'ev-orange';
    case 'device_revoked':
      return 'ev-red';
    case 'pending_records_rejected':
      return 'ev-orange';
    case 'revocation_policy_applied':
      return 'ev-purple';
    case 'reputation_update':
      return 'ev-blue';
    case 'manual_alert':
      return 'ev-amber';
    case 'manual_response_missed':
      return 'ev-red';
    case 'simulation_finished':
      return 'ev-green';
    case 'simulation_error':
      return 'ev-red';
    default:
      return 'ev-slate';
  }
}

function hashShort(v: unknown): string {
  if (typeof v !== 'string') return '—';
  return v.length > 12 ? `${v.slice(0, 10)}…` : v;
}

function joinParts(parts: (string | null | undefined | false)[]): string {
  return parts.filter((p) => p !== null && p !== undefined && p !== false && p !== '').join(' · ');
}

/** One-line human summary of a backend event (purely derived from ev.data). */
export function describeEvent(ev: LiveEvent): string {
  const d = ev.data || {};
  switch (ev.type) {
    case 'record_generated':
      return joinParts([
        `record ${hashShort(d.record)}`,
        d.device_id,
        d.counter !== undefined ? `#${d.counter}` : null,
        d.malicious ? 'malicious' : null,
      ]);
    case 'record_enqueued':
      return joinParts([`record ${hashShort(d.record)}`, d.device_id, d.queue_len !== undefined ? `queue=${d.queue_len}` : null]);
    case 'record_dequeued':
      return joinParts([
        `record ${hashShort(d.record)}`,
        d.wait_s !== undefined ? `wait=${fmtNum(d.wait_s, 3)}s` : null,
        d.queue_len !== undefined ? `queue=${d.queue_len}` : null,
      ]);
    case 'record_processed':
      return joinParts([
        `record ${hashShort(d.record)}`,
        d.accepted ? 'accepted' : 'rejected',
        d.reason || null,
        d.wait_s !== undefined ? `qwait=${fmtNum(d.wait_s, 3)}s` : null,
        d.service_s !== undefined ? `service=${fmtNum(d.service_s, 3)}s` : null,
      ]);
    case 'record_accepted':
      return joinParts([
        `record ${hashShort(d.record)}`,
        d.device_id,
        d.reason || null,
        d.violation ? 'violation' : null,
        d.reputation !== null && d.reputation !== undefined ? `rep=${fmtNum(d.reputation, 2)}` : null,
      ]);
    case 'record_rejected':
      return joinParts([`record ${hashShort(d.record)}`, d.device_id, d.reason || null]);
    case 'queue_overflow':
      return joinParts(['queue full', d.device_id || null, d.record ? `record ${hashShort(d.record)}` : null, d.reason || null]);
    case 'record_dropped':
      return joinParts([`record ${hashShort(d.record)} dropped`, d.device_id || null, d.reason || null]);
    case 'batch_sealed':
      return joinParts([
        `batch #${d.batch_seq}`,
        `size=${d.size ?? d.n_records ?? '—'}`,
        `root=${hashShort(d.root_short || d.root)}`,
        `attempts=${d.attempts ?? '—'}`,
        d.committed ? 'submitted to ledger' : 'commit failed',
      ]);
    case 'anchor_committed':
      return joinParts([
        `batch #${d.batch_seq}`,
        'anchor committed',
        d.commit_latency_s !== undefined ? `latency=${fmtNum(d.commit_latency_s, 2)}s` : null,
        d.committed_at !== undefined ? `t=${fmtNum(d.committed_at, 1)}s` : null,
      ]);
    case 'tamper_injected':
      return joinParts([
        `record ${hashShort(d.leaf_short || d.record)}`,
        d.device_id || null,
        d.field ? `field=${d.field}` : null,
        d.scenario || null,
      ]);
    case 'tamper_detected':
      return joinParts([
        `batch #${d.batch_seq}`,
        d.trigger || null,
        d.detection_delay_s !== null && d.detection_delay_s !== undefined ? `delay=${fmtNum(d.detection_delay_s, 2)}s` : null,
      ]);
    case 'audit_completed':
      return joinParts([
        `trigger=${d.trigger ?? '—'}`,
        d.batches_checked !== undefined ? `batches=${d.batches_checked}` : null,
        d.records_checked !== undefined ? `records=${d.records_checked}` : null,
        d.detected ? 'TAMPER DETECTED' : 'clean',
        d.cpu_ms !== undefined ? `cpu=${fmtNum(d.cpu_ms, 2)}ms` : null,
      ]);
    case 'device_compromised':
      return joinParts([d.device_id, 'compromised', d.t !== undefined ? `t=${fmtNum(d.t, 1)}s` : null]);
    case 'device_revoked':
      return joinParts([d.device_id, 'revoked', d.reason || null, d.reputation !== null && d.reputation !== undefined ? `rep=${fmtNum(d.reputation, 2)}` : null]);
    case 'pending_records_rejected':
      return joinParts([d.device_id, `${d.count ?? 0} pending record(s) rejected`, d.policy || null]);
    case 'revocation_policy_applied':
      return joinParts([`policy=${d.policy ?? '—'}`, d.device_id || null, d.rejected !== undefined ? `rejected=${d.rejected}` : null]);
    case 'reputation_update':
      return joinParts([d.device_id, `rep=${fmtNum(d.reputation, 3)}`, d.violation ? 'after violation' : null, d.t !== undefined ? `t=${fmtNum(d.t, 1)}s` : null]);
    case 'manual_alert':
      return joinParts([d.device_id, 'manual alert raised', d.profile ? `profile=${d.profile}` : null]);
    case 'manual_response_missed':
      return joinParts([d.device_id, 'manual response missed']);
    case 'malicious_record_emitted':
      return joinParts([d.device_id, `malicious record ${hashShort(d.record)}`, d.violation_type ? `type=${d.violation_type}` : null]);
    case 'simulation_finished':
      return joinParts(['simulation finished', d.status || null, d.sim_time !== undefined ? `sim_time=${fmtNum(d.sim_time, 1)}s` : null]);
    case 'simulation_error':
      return joinParts(['simulation error', d.error || null]);
    default: {
      const entries = Object.entries(d).slice(0, 5);
      if (!entries.length) return ev.type;
      return entries
        .map(([k, v]) => {
          if (v === null || v === undefined) return `${k}=—`;
          if (typeof v === 'object') return `${k}=${JSON.stringify(v).slice(0, 40)}`;
          const s = String(v);
          return `${k}=${s.length > 24 ? `${s.slice(0, 10)}…` : s}`;
        })
        .join(' · ');
    }
  }
}

// ------------------------------------------------------------ statuses ------
export function runStatusClass(status: string | null | undefined): string {
  switch ((status || '').toLowerCase()) {
    case 'completed':
      return 'badge-green';
    case 'running':
      return 'badge-blue';
    case 'queued':
    case 'pending':
      return 'badge-slate';
    case 'failed':
    case 'error':
      return 'badge-red';
    case 'cancelled':
    case 'stopped':
      return 'badge-orange';
    default:
      return 'badge-slate';
  }
}

export function sessionStatusClass(status: string | null | undefined): string {
  switch ((status || '').toLowerCase()) {
    case 'running':
      return 'badge-green';
    case 'paused':
      return 'badge-amber';
    case 'finished':
      return 'badge-blue';
    case 'error':
      return 'badge-red';
    case 'stopped':
      return 'badge-orange';
    case 'created':
    default:
      return 'badge-slate';
  }
}

export function batchStatusClass(status: string | null | undefined): string {
  switch (status) {
    case 'Anchored':
      return 'badge-green';
    case 'Pending':
      return 'badge-blue';
    case 'Detected':
      return 'badge-purple';
    case 'Tampered':
      return 'badge-red';
    case 'Failed':
      return 'badge-red';
    default:
      return 'badge-slate';
  }
}

export function recordStatusClass(status: string | null | undefined): string {
  switch (status) {
    case 'Anchored':
      return 'badge-green';
    case 'Accepted':
      return 'badge-teal';
    case 'Pending':
      return 'badge-blue';
    case 'Rejected':
      return 'badge-orange';
    case 'Tampered':
      return 'badge-red';
    case 'Detected':
      return 'badge-purple';
    default:
      return 'badge-slate';
  }
}

export const CHART_COLORS = [
  '#2563eb',
  '#dc2626',
  '#16a34a',
  '#d97706',
  '#7c3aed',
  '#0891b2',
  '#db2777',
  '#65a30d',
  '#9333ea',
  '#ea580c',
];
