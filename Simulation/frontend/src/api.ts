/**
 * Typed fetch helpers for the TrustChain-IoT FastAPI backend.
 * All paths are relative to /api (proxied by Vite in dev, served by FastAPI in prod).
 */
import type {
  CompareResponse,
  CompareSpec,
  CreateRunResponse,
  DefaultsResponse,
  ExperimentFilters,
  ExperimentRowsResponse,
  ExperimentsResponse,
  FilterOptions,
  HealthResponse,
  LiveControlResponse,
  LiveCreateResponse,
  LiveDeviceDetail,
  LiveEventsResponse,
  LiveRecordsResponse,
  LiveSessionListItem,
  LiveSnapshot,
  LiveTimeseries,
  RunDetail,
  RunResults,
  RunSummary,
  RunsListResponse,
  ScenarioConfig,
  ScenarioId,
  SummaryResponse,
  ValidationIssue,
  ValidationResult,
} from './types';

export const API_BASE = '/api';

export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(status: number, message: string, payload?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

type QueryValue = string | number | boolean | null | undefined;

export function buildQuery(params?: Record<string, QueryValue>): string {
  if (!params) return '';
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue;
    sp.append(key, String(value));
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

function describeDetail(payload: unknown): string | null {
  if (payload == null) return null;
  if (typeof payload === 'string') return payload;
  if (typeof payload === 'object') {
    const obj = payload as Record<string, unknown>;
    const detail = obj.detail ?? obj.errors ?? obj.message;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      const parts = detail.map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object') {
          const rec = item as Record<string, unknown>;
          const loc = Array.isArray(rec.loc) ? rec.loc.join('.') : '';
          const msg = typeof rec.msg === 'string' ? rec.msg : JSON.stringify(rec);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return String(item);
      });
      return parts.slice(0, 3).join('; ');
    }
  }
  return null;
}

async function parseResponse<T>(res: Response): Promise<T> {
  const text = await res.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }
  if (!res.ok) {
    const msg = describeDetail(payload) || `HTTP ${res.status} ${res.statusText}`;
    throw new ApiError(res.status, msg, payload);
  }
  return payload as T;
}

export async function apiGet<T>(
  path: string,
  params?: Record<string, QueryValue>,
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}${buildQuery(params)}`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
  });
  return parseResponse<T>(res);
}

export async function apiPost<T>(
  path: string,
  body?: unknown,
  params?: Record<string, QueryValue>,
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}${buildQuery(params)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return parseResponse<T>(res);
}

export async function apiDelete<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'DELETE',
    headers: { Accept: 'application/json' },
  });
  return parseResponse<T>(res);
}

/** Human-readable message for any thrown error. */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return String(err);
}

// ------------------------------------------------------------ filters util ---
/** Convert internal filter map (seed as string) into backend query params. */
export function filtersToQuery(filters: ExperimentFilters): Record<string, QueryValue> {
  const q: Record<string, QueryValue> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === '') continue;
    if (key === 'seed') {
      const n = Number(value);
      q.seed = Number.isFinite(n) ? n : value;
    } else {
      q[key] = value;
    }
  }
  return q;
}

/** Convert internal filter map into a CompareSpec. */
export function filtersToSpec(experiment: string, filters: ExperimentFilters): CompareSpec {
  const spec: CompareSpec = { experiment };
  const rec = spec as unknown as Record<string, unknown>;
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === '') continue;
    if (key === 'seed') {
      const n = Number(value);
      if (Number.isFinite(n)) spec.seed = n;
    } else {
      rec[key] = value;
    }
  }
  return spec;
}

// ------------------------------------------------------------------- API ----
export const api = {
  // meta
  health: () => apiGet<HealthResponse>('/health'),

  // configs
  defaults: (scenario: ScenarioId | string) =>
    apiGet<DefaultsResponse>(`/configs/defaults/${encodeURIComponent(scenario)}`),

  async validateConfig(config: ScenarioConfig): Promise<ValidationResult> {
    try {
      const res = await apiPost<{ valid: boolean; config?: ScenarioConfig }>('/configs/validate', {
        config,
      });
      if (res.valid && res.config) return { valid: true, config: res.config };
      return { valid: false, errors: [{ msg: 'Backend reported an invalid configuration' }] };
    } catch (err) {
      if (err instanceof ApiError && err.status === 422) {
        const payload = err.payload as Record<string, unknown> | null;
        const list = (payload?.errors ?? payload?.detail ?? []) as unknown;
        const errors: ValidationIssue[] = Array.isArray(list)
          ? (list as ValidationIssue[])
          : [{ msg: String(list) }];
        return { valid: false, errors };
      }
      throw err;
    }
  },

  // batch runs
  listRuns: () => apiGet<RunsListResponse>('/runs'),
  createRun: (config: ScenarioConfig, jobs: number) =>
    apiPost<CreateRunResponse>('/runs', { config, jobs }),
  getRun: (id: string) => apiGet<RunDetail>(`/runs/${encodeURIComponent(id)}`),
  getRunResults: (id: string) => apiGet<RunResults>(`/runs/${encodeURIComponent(id)}/results`),
  cancelRun: (id: string) =>
    apiPost<{ run_id: string; cancelled: boolean }>(`/runs/${encodeURIComponent(id)}/cancel`),
  deleteRun: (id: string) =>
    apiDelete<{ deleted: boolean; run_id: string }>(`/runs/${encodeURIComponent(id)}`),
  runExportUrl: (id: string, format: 'csv' | 'json') =>
    `${API_BASE}/runs/${encodeURIComponent(id)}/export?format=${format}`,

  // experiments / metrics
  listExperiments: () => apiGet<ExperimentsResponse>('/experiments'),
  experimentFilters: (experiment: string) =>
    apiGet<FilterOptions>(`/experiments/${encodeURIComponent(experiment)}/filters`),
  experimentSummary: (experiment: string, filters: ExperimentFilters) =>
    apiGet<SummaryResponse>(
      `/experiments/${encodeURIComponent(experiment)}/summary`,
      filtersToQuery(filters),
    ),
  experimentRows: (experiment: string, filters: ExperimentFilters, limit = 50, offset = 0) =>
    apiGet<ExperimentRowsResponse>(`/experiments/${encodeURIComponent(experiment)}/rows`, {
      ...filtersToQuery(filters),
      limit,
      offset,
    }),
  experimentExportUrl: (experiment: string, format: 'csv' | 'json', filters: ExperimentFilters) =>
    `${API_BASE}/experiments/${encodeURIComponent(experiment)}/export${buildQuery({
      format,
      ...filtersToQuery(filters),
    })}`,
  compare: (specs: CompareSpec[]) => apiPost<CompareResponse>('/compare', { specs }),

  // live sessions
  createLiveSession: (config: ScenarioConfig, autostart = true) =>
    apiPost<LiveCreateResponse>('/live/sessions', { config, autostart }),
  listLiveSessions: () => apiGet<{ sessions: LiveSessionListItem[] }>('/live/sessions'),
  getLiveSession: (id: string) =>
    apiGet<LiveSnapshot>(`/live/sessions/${encodeURIComponent(id)}`),
  getLiveEvents: (id: string, after = -1, limit = 500) =>
    apiGet<LiveEventsResponse>(`/live/sessions/${encodeURIComponent(id)}/events`, { after, limit }),
  liveStreamUrl: (id: string, after: number) =>
    `${API_BASE}/live/sessions/${encodeURIComponent(id)}/stream?after=${Math.max(0, Math.floor(after))}`,
  getLiveTimeseries: (id: string) =>
    apiGet<LiveTimeseries>(`/live/sessions/${encodeURIComponent(id)}/timeseries`),
  getLiveRecords: (
    id: string,
    opts: { device_id?: string; status?: string; limit?: number; offset?: number } = {},
  ) =>
    apiGet<LiveRecordsResponse>(`/live/sessions/${encodeURIComponent(id)}/records`, {
      device_id: opts.device_id || undefined,
      status: opts.status || undefined,
      limit: opts.limit ?? 200,
      offset: opts.offset ?? 0,
    }),
  getLiveRecord: (id: string, leaf: string) =>
    apiGet<import('./types').LiveRecord>(
      `/live/sessions/${encodeURIComponent(id)}/records/${encodeURIComponent(leaf)}`,
    ),
  getLiveBatch: (id: string, seq: number) =>
    apiGet<import('./types').LiveBatch>(
      `/live/sessions/${encodeURIComponent(id)}/batches/${seq}`,
    ),
  getLiveDevice: (id: string, deviceId: string) =>
    apiGet<LiveDeviceDetail>(
      `/live/sessions/${encodeURIComponent(id)}/devices/${encodeURIComponent(deviceId)}`,
    ),
  livePause: (id: string) =>
    apiPost<LiveControlResponse>(`/live/sessions/${encodeURIComponent(id)}/pause`),
  liveResume: (id: string) =>
    apiPost<LiveControlResponse>(`/live/sessions/${encodeURIComponent(id)}/resume`),
  liveStep: (id: string, n = 1) =>
    apiPost<LiveControlResponse>(`/live/sessions/${encodeURIComponent(id)}/step`, { n }),
  liveSpeed: (id: string, speed: number) =>
    apiPost<LiveControlResponse>(`/live/sessions/${encodeURIComponent(id)}/speed`, { speed }),
  liveReset: (id: string) =>
    apiPost<LiveSnapshot>(`/live/sessions/${encodeURIComponent(id)}/reset`),
  deleteLiveSession: (id: string) =>
    apiDelete<{ deleted: boolean; session_id: string }>(
      `/live/sessions/${encodeURIComponent(id)}`,
    ),
};

/** Run object helper (status badge semantic). */
export function isRunActive(run: Pick<RunSummary, 'status'> | null | undefined): boolean {
  if (!run) return false;
  return ['queued', 'pending', 'running', 'starting'].includes(String(run.status).toLowerCase());
}
