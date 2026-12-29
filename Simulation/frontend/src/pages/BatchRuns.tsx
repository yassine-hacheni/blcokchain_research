import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api, errorMessage, isRunActive } from '../api';
import {
  Badge,
  Card,
  EmptyState,
  ErrorBox,
  NoticeBox,
  Spinner,
  ValidationErrors,
} from '../components/Common';
import type {
  Row,
  RunDetail,
  RunResults,
  RunSummary,
  ScenarioConfig,
  ScenarioId,
  ValidationIssue,
} from '../types';
import {
  fmtInt,
  fmtMeanStd,
  fmtNum,
  metricLabel,
  parseJsonText,
  runStatusClass,
  truncate,
} from '../utils';

const IDLE_ISSUES: ValidationIssue[] = [];

function issuesFromError(err: unknown): ValidationIssue[] | null {
  if (!(err instanceof ApiError) || err.status !== 422) return null;
  const payload = err.payload as Record<string, unknown> | null;
  const list = (payload?.detail ?? payload?.errors ?? []) as unknown;
  if (Array.isArray(list)) return list as ValidationIssue[];
  if (typeof list === 'string') return [{ msg: list }];
  return [{ msg: err.message }];
}

interface ColSummary {
  column: string;
  n: number;
  mean: number;
  std: number;
  min: number;
  max: number;
  p95: number;
}

function summarizeRows(rows: Row[], columns: string[]): ColSummary[] {
  const out: ColSummary[] = [];
  for (const col of columns) {
    const vals: number[] = [];
    let nonNull = 0;
    for (const row of rows) {
      const v = row[col];
      if (v === null || v === undefined || v === '') continue;
      nonNull += 1;
      if (typeof v === 'number' && Number.isFinite(v)) vals.push(v);
      else if (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v))) vals.push(Number(v));
    }
    if (!nonNull || vals.length !== nonNull) continue;
    const sorted = [...vals].sort((a, b) => a - b);
    const n = vals.length;
    const mean = vals.reduce((a, b) => a + b, 0) / n;
    const variance = n > 1 ? vals.reduce((a, b) => a + (b - mean) ** 2, 0) / (n - 1) : 0;
    const p95 = sorted[Math.min(n - 1, Math.max(0, Math.ceil(0.95 * n) - 1))];
    out.push({ column: col, n, mean, std: Math.sqrt(variance), min: sorted[0], max: sorted[n - 1], p95 });
  }
  return out;
}

function cellText(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return fmtNum(v, Number.isInteger(v) ? 0 : 4);
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

function formatDate(ts: string | null | undefined): string {
  if (!ts) return '—';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString();
}

export function BatchRuns() {
  const [scenario, setScenario] = useState<ScenarioId>('s1');
  const [configText, setConfigText] = useState('');
  const [defaultsLoading, setDefaultsLoading] = useState(true);
  const [defaultsError, setDefaultsError] = useState<string | null>(null);
  const [issues, setIssues] = useState<ValidationIssue[]>(IDLE_ISSUES);
  const [checkMessage, setCheckMessage] = useState<string | null>(null);
  const [checkOk, setCheckOk] = useState(false);
  const [jobs, setJobs] = useState(2);
  const [submitting, setSubmitting] = useState(false);
  const [validating, setValidating] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [runsLoaded, setRunsLoaded] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [runResults, setRunResults] = useState<RunResults | null>(null);
  const [resultsError, setResultsError] = useState<string | null>(null);
  const [resultsLoading, setResultsLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);

  const selectedRef = useRef<string | null>(null);
  const resultsFetchedRef = useRef<string | null>(null);
  const defaultsNonceRef = useRef(0);

  useEffect(() => {
    selectedRef.current = selectedRunId;
  }, [selectedRunId]);

  // ------------------------------------------------- default config loader ---
  const loadDefaults = async (s: ScenarioId, keepMessages = false) => {
    const nonce = ++defaultsNonceRef.current;
    setDefaultsLoading(true);
    setDefaultsError(null);
    if (!keepMessages) {
      setIssues(IDLE_ISSUES);
      setCheckMessage(null);
      setCheckOk(false);
    }
    try {
      const res = await api.defaults(s);
      if (nonce !== defaultsNonceRef.current) return;
      setConfigText(JSON.stringify(res.config, null, 2));
    } catch (err) {
      if (nonce !== defaultsNonceRef.current) return;
      setDefaultsError(errorMessage(err));
    } finally {
      if (nonce === defaultsNonceRef.current) setDefaultsLoading(false);
    }
  };

  useEffect(() => {
    void loadDefaults(scenario);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenario]);

  // ------------------------------------------------------ polling runs list --
  useEffect(() => {
    let cancelled = false;

    const fetchResults = async (runId: string) => {
      if (resultsFetchedRef.current === runId) return;
      resultsFetchedRef.current = runId;
      setResultsLoading(true);
      setResultsError(null);
      try {
        const res = await api.getRunResults(runId);
        if (cancelled || selectedRef.current !== runId) return;
        setRunResults(res);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          resultsFetchedRef.current = null; // retry on a later poll
        } else {
          setResultsError(errorMessage(err));
        }
      } finally {
        if (!cancelled && selectedRef.current === runId) setResultsLoading(false);
      }
    };

    const tick = async () => {
      try {
        const listRes = await api.listRuns();
        if (cancelled) return;
        setRuns(listRes.runs || []);
        setRunsError(null);
        setRunsLoaded(true);
        const sel = selectedRef.current;
        if (sel) {
          try {
            const detail = await api.getRun(sel);
            if (cancelled || selectedRef.current !== sel) return;
            setRunDetail(detail);
            setDetailError(null);
            if (detail.status === 'completed') void fetchResults(sel);
          } catch (err) {
            if (cancelled) return;
            if (err instanceof ApiError && err.status === 404) {
              setDetailError('This run no longer exists on the backend.');
              setRunDetail(null);
            } else {
              setDetailError(errorMessage(err));
            }
          }
        }
      } catch (err) {
        if (!cancelled) {
          setRunsError(errorMessage(err));
          setRunsLoaded(true);
        }
      }
    };

    void tick();
    const timer = window.setInterval(() => {
      void tick();
    }, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  // ------------------------------------------------------------- selection ---
  const selectRun = async (id: string | null) => {
    setSelectedRunId(id);
    selectedRef.current = id;
    setRunDetail(null);
    setDetailError(null);
    setRunResults(null);
    setResultsError(null);
    resultsFetchedRef.current = null;
    if (!id) return;
    try {
      const detail = await api.getRun(id);
      if (selectedRef.current !== id) return;
      setRunDetail(detail);
    } catch (err) {
      if (selectedRef.current === id) setDetailError(errorMessage(err));
    }
  };

  // ------------------------------------------------------------- validating --
  const parseDraft = (): ScenarioConfig | null => {
    const parsed = parseJsonText(configText);
    if (!parsed.ok) {
      setIssues([{ msg: `JSON parse error: ${parsed.error}` }]);
      setCheckMessage(null);
      setCheckOk(false);
      return null;
    }
    if (!parsed.value || typeof parsed.value !== 'object' || Array.isArray(parsed.value)) {
      setIssues([{ msg: 'Config must be a JSON object.' }]);
      setCheckMessage(null);
      setCheckOk(false);
      return null;
    }
    return parsed.value as ScenarioConfig;
  };

  const validateDraft = async (normaliseText: boolean): Promise<ScenarioConfig | null> => {
    const draft = parseDraft();
    if (!draft) return null;
    setValidating(true);
    setSubmitError(null);
    try {
      const res = await api.validateConfig(draft);
      if (res.valid) {
        setIssues(IDLE_ISSUES);
        setCheckOk(true);
        setCheckMessage(`Configuration valid · scenario=${res.config.scenario} (normalized by backend).`);
        if (normaliseText) setConfigText(JSON.stringify(res.config, null, 2));
        return res.config;
      }
      setIssues(res.errors);
      setCheckOk(false);
      setCheckMessage(null);
      return null;
    } catch (err) {
      setIssues([{ msg: errorMessage(err) }]);
      setCheckOk(false);
      setCheckMessage(null);
      return null;
    } finally {
      setValidating(false);
    }
  };

  const handleValidateClick = () => {
    void validateDraft(false);
  };

  const handleSubmit = async () => {
    if (submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    setNotice(null);
    try {
      const validated = await validateDraft(true);
      if (!validated) {
        setSubmitError('Configuration did not pass backend validation; run not submitted.');
        return;
      }
      const created = await api.createRun(validated, jobs);
      setNotice(
        `Run ${created.run_id} queued (${created.total_runs} run(s) to execute with jobs=${jobs}). Config saved at ${created.config_path}.`,
      );
      await selectRun(created.run_id);
      try {
        const listRes = await api.listRuns();
        setRuns(listRes.runs || []);
      } catch {
        /* the poller will refresh the list shortly */
      }
    } catch (err) {
      const errIssues = issuesFromError(err);
      if (errIssues) setIssues(errIssues);
      setSubmitError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async (id: string) => {
    setActionBusy(`cancel:${id}`);
    setSubmitError(null);
    try {
      await api.cancelRun(id);
      const listRes = await api.listRuns();
      setRuns(listRes.runs || []);
    } catch (err) {
      setSubmitError(errorMessage(err));
    } finally {
      setActionBusy(null);
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm(`Delete batch run ${id}? This removes the run record from the backend list.`)) return;
    setActionBusy(`delete:${id}`);
    setSubmitError(null);
    try {
      await api.deleteRun(id);
      if (selectedRef.current === id) {
        setSelectedRunId(null);
        selectedRef.current = null;
        setRunDetail(null);
        setRunResults(null);
        resultsFetchedRef.current = null;
      }
      const listRes = await api.listRuns();
      setRuns(listRes.runs || []);
    } catch (err) {
      setSubmitError(errorMessage(err));
    } finally {
      setActionBusy(null);
    }
  };

  // ---------------------------------------------------------- derived data ---
  const resultsSummary = useMemo(() => {
    if (!runResults) return [];
    return summarizeRows(runResults.rows || [], runResults.columns || []);
  }, [runResults]);

  const selectedSummary = useMemo(
    () => runs.find((r) => r.id === selectedRunId) ?? null,
    [runs, selectedRunId],
  );
  const detail = runDetail ?? selectedSummary;
  const seeds = (detail?.seeds ?? []) as number[];
  const savedVersion = detail?.software_version ?? '—';
  const totalRuns = detail?.total_runs ?? 0;
  const completedRuns = detail?.completed_runs ?? 0;
  const progress = detail?.progress ?? (totalRuns > 0 ? completedRuns / totalRuns : 0);

  return (
    <div className="batch-layout">
      <aside className="batch-sidebar">
        <Card title="Submit a batch run" subtitle="Reproducible subprocess run of the SimPy engine">
          <div className="form-grid form-grid-1">
            <label className="field">
              <span className="field-label">Scenario</span>
              <select
                className="select"
                value={scenario}
                onChange={(e) => setScenario(e.target.value as ScenarioId)}
                disabled={submitting}
                data-testid="batch-scenario"
              >
                <option value="s1">S1 — Statistical anchoring</option>
                <option value="s2">S2 — Revocation strategies</option>
                <option value="s3">S3 — Combined policies</option>
              </select>
            </label>
            <label className="field">
              <span className="field-label">Parallel jobs (1–16)</span>
              <input
                type="number"
                className="input"
                min={1}
                max={16}
                step={1}
                value={jobs}
                onChange={(e) => {
                  const n = Number(e.target.value);
                  if (Number.isFinite(n)) setJobs(Math.min(16, Math.max(1, Math.trunc(n))));
                }}
                disabled={submitting}
                data-testid="batch-jobs"
              />
            </label>
          </div>

          <div className="field">
            <span className="field-label">Configuration JSON (prefilled from /api/configs/defaults/{scenario})</span>
            {defaultsLoading ? (
              <div className="empty-state">
                <Spinner label="Loading default config…" />
              </div>
            ) : defaultsError ? (
              <ErrorBox>{defaultsError}</ErrorBox>
            ) : (
              <textarea
                className="json-textarea"
                rows={22}
                spellCheck={false}
                value={configText}
                onChange={(e) => {
                  setConfigText(e.target.value);
                  setIssues(IDLE_ISSUES);
                  setCheckMessage(null);
                  setCheckOk(false);
                }}
                disabled={submitting}
                data-testid="batch-config-textarea"
                aria-label="Batch run configuration JSON"
              />
            )}
          </div>

          <div className="json-editor-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleSubmit}
              disabled={submitting || validating || defaultsLoading || !configText}
              data-testid="batch-submit"
            >
              {submitting ? 'Submitting…' : '▶ Submit batch run'}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleValidateClick}
              disabled={submitting || validating || defaultsLoading || !configText}
              data-testid="batch-validate"
            >
              {validating ? 'Validating…' : 'Validate config'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => void loadDefaults(scenario)}
              disabled={submitting || defaultsLoading}
            >
              Reload defaults
            </button>
          </div>
          <div className="field-hint">
            The submitted config is validated by <code>/api/configs/validate</code> and saved by the backend
            (config, seeds, engine version, raw CSV). Runs execute in a backend subprocess (<code>python -m
            src.run</code>). Default configs expand to many specs × seeds — reduce <code>seeds</code> in the
            JSON for quick tests.
          </div>
          {issues.length > 0 ? (
            <ValidationErrors issues={issues} />
          ) : checkMessage ? (
            <div className={`inline-status ${checkOk ? 'inline-ok' : 'inline-error'}`}>{checkMessage}</div>
          ) : null}
          {submitError && <ErrorBox onDismiss={() => setSubmitError(null)}>{submitError}</ErrorBox>}
          {notice && <NoticeBox onDismiss={() => setNotice(null)}>{notice}</NoticeBox>}
        </Card>
      </aside>

      <main className="batch-main">
        <Card
          title="Batch runs"
          subtitle={`Runs stored by the backend · auto-refresh every 1.5 s${runsError ? ' · error: ' + runsError : ''}`}
          bodyClassName="table-card-body"
        >
          {!runsLoaded ? (
            <div className="empty-state">
              <Spinner label="Loading runs…" />
            </div>
          ) : runs.length === 0 ? (
            <EmptyState>No batch runs yet. Validate and submit a configuration on the left.</EmptyState>
          ) : (
            <div className="table-scroll">
              <table className="data-table" data-testid="runs-table">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Scenario</th>
                    <th>Status</th>
                    <th>Progress</th>
                    <th>Created</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => {
                    const active = isRunActive(run);
                    const total = run.total_runs ?? 0;
                    const done = run.completed_runs ?? 0;
                    const prog = run.progress ?? (total > 0 ? done / total : 0);
                    return (
                      <tr
                        key={run.id}
                        className={`${selectedRunId === run.id ? 'row-selected ' : ''}clickable`}
                        onClick={() => void selectRun(run.id)}
                        data-testid={`run-row-${run.id}`}
                      >
                        <td className="mono">{run.id}</td>
                        <td>{run.scenario}</td>
                        <td>
                          <Badge className={runStatusClass(run.status)}>{run.status}</Badge>
                        </td>
                        <td>
                          <div className="run-progress">
                            <div className="progress-bar progress-bar-sm">
                              <div
                                className={`progress-fill${run.status === 'failed' ? ' progress-fill-red' : ''}`}
                                style={{ width: `${Math.min(100, Math.max(0, prog * 100)).toFixed(1)}%` }}
                              />
                            </div>
                            <span className="run-progress-text">
                              {done}/{total} ({Math.round(prog * 100)}%)
                            </span>
                          </div>
                        </td>
                        <td title={run.created_at}>{formatDate(run.created_at)}</td>
                        <td onClick={(e) => e.stopPropagation()}>
                          <div className="row-actions">
                            <button
                              type="button"
                              className="btn btn-ghost btn-xs"
                              onClick={() => void selectRun(run.id)}
                            >
                              View
                            </button>
                            {active && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-xs"
                                disabled={actionBusy === `cancel:${run.id}`}
                                onClick={() => void handleCancel(run.id)}
                              >
                                Cancel
                              </button>
                            )}
                            {run.status === 'completed' && (
                              <>
                                <a
                                  className="btn btn-ghost btn-xs"
                                  href={api.runExportUrl(run.id, 'csv')}
                                  download
                                >
                                  CSV
                                </a>
                                <a
                                  className="btn btn-ghost btn-xs"
                                  href={api.runExportUrl(run.id, 'json')}
                                  download
                                >
                                  JSON
                                </a>
                              </>
                            )}
                            <button
                              type="button"
                              className="btn btn-danger-ghost btn-xs"
                              disabled={actionBusy === `delete:${run.id}`}
                              onClick={() => void handleDelete(run.id)}
                            >
                              Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {!selectedRunId ? (
          <div className="card welcome-card">
            <h2>Select or submit a batch run</h2>
            <p>
              Completed runs expose their raw rows, summary statistics and CSV/JSON downloads. Each run stores the
              exact configuration, seeds and engine version used by the backend subprocess, so results can be
              reproduced outside the browser.
            </p>
          </div>
        ) : (
          <>
            <Card
              title={`Run ${selectedRunId}`}
              subtitle="Saved metadata, log tail and exports"
              actions={
                detail && (
                  <div className="row-actions">
                    {detail.status === 'completed' && (
                      <>
                        <a className="btn btn-secondary btn-sm" href={api.runExportUrl(detail.id, 'csv')} download>
                          ⬇ CSV
                        </a>
                        <a className="btn btn-secondary btn-sm" href={api.runExportUrl(detail.id, 'json')} download>
                          ⬇ JSON
                        </a>
                      </>
                    )}
                    {isRunActive(detail) && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={actionBusy === `cancel:${detail.id}`}
                        onClick={() => void handleCancel(detail.id)}
                      >
                        Cancel run
                      </button>
                    )}
                  </div>
                )
              }
            >
              {detailError && <ErrorBox>{detailError}</ErrorBox>}
              {!detail ? (
                <div className="empty-state">
                  <Spinner label="Loading run…" />
                </div>
              ) : (
                <>
                  <div className="detail-meta-grid">
                    <div>
                      <span className="meta-k">Status</span>
                      <span className="meta-v">
                        <Badge className={runStatusClass(detail.status)}>{detail.status}</Badge>
                      </span>
                    </div>
                    <div>
                      <span className="meta-k">Scenario</span>
                      <span className="meta-v">{detail.scenario}</span>
                    </div>
                    <div>
                      <span className="meta-k">Engine version</span>
                      <span className="meta-v mono">{savedVersion}</span>
                    </div>
                    <div>
                      <span className="meta-k">Seeds</span>
                      <span className="meta-v" title={seeds.join(', ')}>
                        {seeds.length ? `${seeds.length} seed(s): ${truncate(seeds.slice(0, 12).join(', '), 42)}` : '—'}
                      </span>
                    </div>
                    <div>
                      <span className="meta-k">Progress</span>
                      <span className="meta-v">
                        {completedRuns}/{totalRuns} runs · {Math.round(progress * 100)}%
                      </span>
                    </div>
                    <div>
                      <span className="meta-k">Created</span>
                      <span className="meta-v">{formatDate(detail.created_at)}</span>
                    </div>
                    <div>
                      <span className="meta-k">Started</span>
                      <span className="meta-v">{formatDate(detail.started_at)}</span>
                    </div>
                    <div>
                      <span className="meta-k">Finished</span>
                      <span className="meta-v">{formatDate(detail.finished_at)}</span>
                    </div>
                    <div className="span-2">
                      <span className="meta-k">Results CSV</span>
                      <span className="meta-v mono break-all">{detail.results_csv || '—'}</span>
                    </div>
                    <div className="span-2">
                      <span className="meta-k">Log path</span>
                      <span className="meta-v mono break-all">{String(detail.log_path ?? '—')}</span>
                    </div>
                  </div>
                  {detail.error && <ErrorBox>Run error: {detail.error}</ErrorBox>}

                  <details className="details-block">
                    <summary>Saved configuration, seeds &amp; version (JSON)</summary>
                    <pre className="code-block">
                      {JSON.stringify(
                        {
                          run_id: detail.id,
                          scenario: detail.scenario,
                          software_version: detail.software_version,
                          seeds: detail.seeds,
                          config: detail.config ?? (detail.metadata as any)?.config ?? null,
                        },
                        null,
                        2,
                      )}
                    </pre>
                  </details>

                  <div className="detail-section-title">Log tail</div>
                  <pre className="log-tail" data-testid="run-log-tail">
                    {typeof detail.log_tail === 'string' ? detail.log_tail : 'No log output yet.'}
                  </pre>
                </>
              )}
            </Card>

            <Card
              title="Results"
              subtitle={
                runResults
                  ? `${fmtInt(runResults.rows.length)} row(s) · ${runResults.columns.length} column(s)`
                  : 'Raw rows and summary metrics of the completed run'
              }
              bodyClassName="table-card-body"
            >
              {resultsLoading && !runResults && (
                <div className="empty-state">
                  <Spinner label="Loading results…" />
                </div>
              )}
              {resultsError && <ErrorBox onDismiss={() => setResultsError(null)}>{resultsError}</ErrorBox>}
              {!runResults && !resultsLoading && !resultsError && (
                <EmptyState>
                  Results become available when the backend marks the run as <code>completed</code>.
                </EmptyState>
              )}
              {runResults && (
                <>
                  {resultsSummary.length === 0 ? (
                    <EmptyState>The run produced no numeric columns to summarise.</EmptyState>
                  ) : (
                    <>
                      <div className="detail-section-title">Summary metrics (computed from the returned rows)</div>
                      <div className="table-scroll">
                        <table className="data-table" data-testid="run-summary-table">
                          <thead>
                            <tr>
                              <th>Metric</th>
                              <th>n</th>
                              <th>mean ± std</th>
                              <th>min</th>
                              <th>p95</th>
                              <th>max</th>
                            </tr>
                          </thead>
                          <tbody>
                            {resultsSummary.map((s) => (
                              <tr key={s.column}>
                                <td title={s.column}>{metricLabel(s.column)}</td>
                                <td>{s.n}</td>
                                <td>{fmtMeanStd(s.mean, s.std, 4)}</td>
                                <td>{fmtNum(s.min, 4)}</td>
                                <td>{fmtNum(s.p95, 4)}</td>
                                <td>{fmtNum(s.max, 4)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}

                  <div className="detail-section-title">
                    Rows ({fmtInt(runResults.rows.length)} total{runResults.rows.length > 200 ? ', showing first 200' : ''})
                  </div>
                  {runResults.rows.length === 0 ? (
                    <EmptyState>No result rows returned.</EmptyState>
                  ) : (
                    <div className="table-scroll table-scroll-tall">
                      <table className="data-table data-table-compact" data-testid="run-results-table">
                        <thead>
                          <tr>
                            {runResults.columns.map((c) => (
                              <th key={c} title={c}>
                                {c}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {runResults.rows.slice(0, 200).map((row, i) => (
                            <tr key={i}>
                              {runResults.columns.map((c) => (
                                <td key={c}>{cellText(row[c])}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </Card>
          </>
        )}
      </main>
    </div>
  );
}
