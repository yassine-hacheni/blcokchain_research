/**
 * Shared TypeScript types mirroring the FastAPI backend contract (backend/app.py).
 * Everything shown in the UI is data returned by the backend; nothing here
 * encodes simulation outcomes.
 */

export type ScenarioId = 's1' | 's2' | 's3';

/** Validated scenario configuration object (dynamic keys, see backend/models.py). */
export type ScenarioConfig = Record<string, any>;

export type Row = Record<string, any>;

// ----------------------------------------------------------------- health ---
export interface HealthResponse {
  status: string;
  service?: string;
  version: string;
  time?: string;
  results_dir?: string;
}

// ---------------------------------------------------------------- configs ---
export interface DefaultsResponse {
  scenario: ScenarioId | string;
  config: ScenarioConfig;
}

export interface ValidationIssue {
  loc?: (string | number)[];
  msg?: string;
  type?: string;
  [key: string]: unknown;
}

export type ValidationResult =
  | { valid: true; config: ScenarioConfig }
  | { valid: false; errors: ValidationIssue[] };

// ------------------------------------------------------------- batch runs ---
export interface RunSummary {
  id: string;
  scenario: string;
  status: string;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  progress?: number | null;
  total_runs?: number | null;
  completed_runs?: number | null;
  results_csv?: string | null;
  results_json?: string | null;
  error?: string | null;
  software_version?: string | null;
  seeds?: number[] | null;
  config?: ScenarioConfig | null;
  metadata?: Record<string, unknown> | null;
  [key: string]: unknown;
}

export interface RunDetail extends RunSummary {
  log_tail?: string | null;
}

export interface CreateRunResponse {
  run_id: string;
  status: string;
  scenario: string;
  total_runs: number;
  config_path: string;
}

export interface RunsListResponse {
  runs: RunSummary[];
}

export interface RunTraceTimeseries {
  queue?: [number, number][];
  throughput?: [number, number][];
  reputation?: unknown[];
  [key: string]: unknown;
}

export interface RunResults extends RunDetail {
  rows: Row[];
  columns: string[];
  timeseries?: RunTraceTimeseries;
}

export interface RunRowsResponse {
  run_id: string;
  total: number;
  columns: string[];
  rows: Row[];
}

// ------------------------------------------------------------ experiments ---
export interface ExperimentInfo {
  experiment: string;
  path: string;
  rows: number;
  columns: string[];
  scenario: string;
}

export interface ExperimentsResponse {
  experiments: ExperimentInfo[];
  api_runs: number;
}

export interface FilterOptions {
  experiments?: string[];
  seeds?: (number | string)[];
  subscenarios?: string[];
  attack_types?: string[];
  strategies?: string[];
  methods?: string[];
  policies?: string[];
  audit_strategies?: string[];
  tamper_scenarios?: string[];
  batch_sizes?: (number | string)[];
  intervals_s?: (number | string)[];
  lambda_levels?: (number | string)[];
}

/** Filter keys accepted as query params by summary/rows/export/compare. */
export type ExperimentFilterKey =
  | 'seed'
  | 'subscenario'
  | 'attack_type'
  | 'strategy'
  | 'method'
  | 'policy'
  | 'tamper_scenario'
  | 'audit_strategy';

export type ExperimentFilters = Partial<Record<ExperimentFilterKey, string>>;

export interface MetricStat {
  mean: number | null;
  std: number | null;
  median: number | null;
  p95: number | null;
  n: number;
}

export type MetricsMap = Record<string, MetricStat>;

export interface SummaryGroup {
  label: string;
  key: Record<string, any>;
  n: number;
  metrics: MetricsMap;
}

export interface SummaryResponse {
  experiment: string;
  total_rows: number;
  metrics: MetricsMap;
  groups: SummaryGroup[];
  columns?: string[];
}

export interface ExperimentRowsResponse {
  experiment?: string;
  total: number;
  columns: string[];
  rows: Row[];
}

export interface CompareSpec {
  experiment: string;
  seed?: number | null;
  subscenario?: string | null;
  attack_type?: string | null;
  strategy?: string | null;
  method?: string | null;
  policy?: string | null;
  tamper_scenario?: string | null;
  audit_strategy?: string | null;
}

export interface CompareResultItem extends SummaryResponse {
  spec: CompareSpec;
}

export interface CompareResponse {
  comparisons: CompareResultItem[];
}

// --------------------------------------------------------- live sessions ---
export interface LiveEvent {
  index: number;
  time: number;
  type: string;
  data: Record<string, any>;
}

export type LiveSessionStatus =
  | 'created'
  | 'running'
  | 'paused'
  | 'finished'
  | 'error'
  | 'stopped';

export interface LiveGatewayInfo {
  queueing_enabled: boolean;
  service_rate_rec_s: number | null;
  queue_capacity: number | null;
  queue_len: number;
  queue_max_len: number;
  batch_size: number | null;
  interval_s: number | null;
  queue_retries: number;
}

export interface LiveStats {
  offered: number;
  accepted: number;
  rejected: number;
  dropped: number;
  violations: number;
  anchored_batches: number;
  anchored_records: number;
  tampered_records: number;
  detections: number;
  revoked_devices: number;
  pending_records: number;
  queue_overflows: number;
  [key: string]: number;
}

export interface LiveDevice {
  device_id: string;
  status: 'active' | 'Revoked' | string;
  reputation: number;
  revoked_at: number | null;
  revocation_reason: string | null;
  compromised_at: number | null;
  records_emitted: number;
  records_accepted: number;
  records_rejected: number;
}

export interface LiveDeviceDetail extends LiveDevice {
  records?: LiveRecord[];
  [key: string]: unknown;
}

export type BatchStatus = 'Pending' | 'Anchored' | 'Tampered' | 'Detected' | 'Failed' | string;

export interface LiveBatch {
  seq: number;
  size: number;
  root: string;
  root_short: string;
  sealed_at: number;
  committed_at: number | null;
  committed: boolean;
  attempts: number;
  failed_attempts: number;
  status: BatchStatus;
  leaves: string[];
  proof_bytes: number[];
  flagged_sources: string[];
  detected_at: number | null;
  anchored_at?: number | null;
  [key: string]: any;
}

export type RecordStatus = 'Pending' | 'Accepted' | 'Rejected' | 'Anchored' | 'Tampered' | 'Detected';

export interface LiveRecord {
  leaf: string;
  leaf_short: string;
  device_id: string;
  counter: number;
  timestamp: number;
  payload: string;
  status: RecordStatus | string;
  reason: string;
  violation: boolean;
  malicious: boolean;
  batch_seq: number | null;
  source_revoked: boolean;
  created_at: number;
  accepted_at?: number | null;
  anchored_at?: number | null;
  detected_at?: number | null;
  service_wait_s?: number;
  service_s?: number;
  [key: string]: any;
}

export interface LiveSnapshot {
  session_id: string;
  scenario: ScenarioId | string;
  status: LiveSessionStatus;
  paused: boolean;
  speed: number;
  time: number;
  duration_s: number;
  warmup_s: number;
  seed: number;
  strategy: string | null;
  policy: string | null;
  gateway: LiveGatewayInfo;
  stats: LiveStats;
  queue_len: number;
  devices: LiveDevice[];
  batches: LiveBatch[];
  records: LiveRecord[];
  record_count: number;
  recent_events: LiveEvent[];
  event_count: number;
}

export interface LiveSessionListItem {
  session_id: string;
  scenario: string;
  status: LiveSessionStatus;
  time: number;
  duration_s: number;
}

export interface LiveEventsResponse {
  session_id?: string;
  events: LiveEvent[];
  last_index: number;
}

export interface ReputationSeries {
  device_id: string;
  points: [number, number][];
}

export interface LiveTimeseries {
  queue: [number, number][];
  throughput: [number, number][];
  reputation: ReputationSeries[];
  time: number;
}

export interface LiveRecordsResponse {
  total: number;
  records: LiveRecord[];
}

export interface LiveControlResponse {
  session_id: string;
  status?: LiveSessionStatus;
  paused?: boolean;
  time?: number;
  speed?: number;
}

export interface LiveCreateResponse extends LiveSnapshot {}

export interface InspectorTarget {
  kind: 'record' | 'batch' | 'device';
  record?: LiveRecord;
  batch?: LiveBatch;
  device?: LiveDevice;
}
