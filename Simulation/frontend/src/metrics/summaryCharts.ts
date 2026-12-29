import type { SummaryGroup } from '../types';
import type { BarDatum } from './MetricBarChart';

/** Keys whose value differs between the returned groups (constant keys are omitted from tick labels). */
export function varyingKeys(groups: SummaryGroup[]): string[] {
  if (!groups.length) return [];
  const keys = Array.from(new Set(groups.flatMap((g) => Object.keys(g.key || {}))));
  return keys.filter((k) => {
    const vals = new Set(
      groups.map((g) => {
        const v = g.key?.[k];
        return v === null || v === undefined ? '__null__' : JSON.stringify(v);
      }),
    );
    return vals.size > 1;
  });
}

function compactGroupLabel(group: SummaryGroup, keys: string[]): string {
  const vals: string[] = [];
  for (const k of keys) {
    const v = group.key?.[k];
    if (v === null || v === undefined || v === '') continue;
    const s = typeof v === 'number' ? String(Math.round(v * 1000) / 1000) : String(v);
    vals.push(s);
  }
  if (!vals.length) return 'all';
  const label = vals.join('/');
  return label.length > 26 ? `${label.slice(0, 24)}…` : label;
}

/** Build Recharts bar data for one metric over the backend-provided groups. */
export function buildBarData(groups: SummaryGroup[], metric: string): BarDatum[] {
  if (!groups.length) return [];
  const varying = varyingKeys(groups);
  const keys = varying.length ? varying : Object.keys(groups[0].key || {});
  const out: BarDatum[] = [];
  for (const g of groups) {
    const ms = g.metrics?.[metric];
    if (!ms || typeof ms.mean !== 'number' || !Number.isFinite(ms.mean)) continue;
    out.push({
      name: compactGroupLabel(g, keys),
      full: g.label || `group (n=${g.n})`,
      mean: ms.mean,
      std: typeof ms.std === 'number' && Number.isFinite(ms.std) ? ms.std : 0,
      n: g.n,
      median: typeof ms.median === 'number' && Number.isFinite(ms.median) ? ms.median : null,
      p95: typeof ms.p95 === 'number' && Number.isFinite(ms.p95) ? ms.p95 : null,
    });
  }
  return out;
}

const PRESET_BY_EXPERIMENT: Record<string, string[]> = {
  s1: ['throughput_rec_s', 'latency_p95_s', 'detection_delay_s', 'anchor_latency_p95_s', 'detection_rate'],
  s1_queue: ['drop_rate', 'queue_len_max', 'queue_wait_mean_s', 'queue_len_mean', 'throughput_rec_s'],
  s1_audit: ['detection_rate', 'audit_workload_records_per_s', 'audit_cpu_ms', 'detection_delay_s'],
  s1_tamper: ['detection_rate', 'detection_delay_s', 'n_anchors'],
  s2: ['damage_window_s', 'fp_rate', 'fn_rate', 'malicious_accepted_before_revocation', 'malicious_accepted'],
  s2_profiles: ['damage_window_s', 'fp_rate', 'fn_rate', 'malicious_accepted_rate'],
  s2_reputation: ['fp_rate', 'fn_rate', 'damage_window_s', 'malicious_accepted_before_revocation'],
  s3: [
    'pending_anchored',
    'pending_rejected',
    'pending_marked',
    'ledger_commit_latency_median_s',
    'ledger_commit_latency_during_attack_median_s',
  ],
};

const KEYWORD_PRESETS: [RegExp, string[]][] = [
  [/s1.*queue|queue/, PRESET_BY_EXPERIMENT.s1_queue],
  [/s1.*audit|audit/, PRESET_BY_EXPERIMENT.s1_audit],
  [/s1.*tamper|tamper/, PRESET_BY_EXPERIMENT.s1_tamper],
  [/s3/, PRESET_BY_EXPERIMENT.s3],
  [/s2.*profile/, PRESET_BY_EXPERIMENT.s2_profiles],
  [/s2.*reputation/, PRESET_BY_EXPERIMENT.s2_reputation],
  [/^s2$|s2_/, PRESET_BY_EXPERIMENT.s2],
  [/^s1$|s1_/, PRESET_BY_EXPERIMENT.s1],
];

/**
 * Choose the chart metrics highlighted for an experiment name, restricted to
 * the metrics actually present in the backend summary.
 */
export function presetMetricsFor(experiment: string, available: string[]): string[] {
  const name = experiment.toLowerCase();
  const has = (m: string) => available.includes(m);
  let wanted = PRESET_BY_EXPERIMENT[name];
  if (!wanted) {
    const match = KEYWORD_PRESETS.find(([re]) => re.test(name));
    wanted = match ? match[1] : available.slice(0, 4);
  }
  const out: string[] = [];
  for (const m of wanted) {
    if (has(m) && !out.includes(m)) out.push(m);
  }
  if (out.length === 0) {
    for (const m of available) {
      if (out.length >= 4) break;
      if (!out.includes(m)) out.push(m);
    }
  }
  return out.slice(0, 6);
}
