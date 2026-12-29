import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, errorMessage } from '../api';
import { Card, EmptyState, ErrorBox, KpiCard, Spinner } from '../components/Common';
import { CompareBuilder } from '../metrics/CompareBuilder';
import { FilterControls } from '../metrics/FilterControls';
import { MetricBarChart } from '../metrics/MetricBarChart';
import { activeFilterCount, filterSummary } from '../metrics/filters';
import { buildBarData, presetMetricsFor } from '../metrics/summaryCharts';
import type {
  ExperimentFilters,
  ExperimentInfo,
  ExperimentRowsResponse,
  FilterOptions,
  SummaryResponse,
} from '../types';
import {
  CHART_COLORS,
  columnLabel,
  fmtInt,
  fmtMeanStd,
  fmtNum,
  metricLabel,
} from '../utils';

function cellText(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return fmtNum(v, Number.isInteger(v) ? 0 : 4);
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

function summaryTotalRows(summary: SummaryResponse | null): number {
  return summary?.total_rows ?? 0;
}

export function MetricsDashboard() {
  const [experiments, setExperiments] = useState<ExperimentInfo[]>([]);
  const [apiRuns, setApiRuns] = useState(0);
  const [expsLoading, setExpsLoading] = useState(true);
  const [expsError, setExpsError] = useState<string | null>(null);

  const [experiment, setExperiment] = useState<string>('');
  const [filtersMeta, setFiltersMeta] = useState<FilterOptions | null>(null);
  const [filtersLoading, setFiltersLoading] = useState(false);
  const [filters, setFilters] = useState<ExperimentFilters>({});

  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [rowsPreview, setRowsPreview] = useState<ExperimentRowsResponse | null>(null);
  const [customMetric, setCustomMetric] = useState('');

  const loadExperiments = useCallback(async (preferExperiment?: string) => {
    setExpsLoading(true);
    setExpsError(null);
    try {
      const res = await api.listExperiments();
      const list = res.experiments || [];
      setExperiments(list);
      setApiRuns(res.api_runs ?? 0);
      const names = list.map((e) => e.experiment);
      setExperiment((prev) => {
        if (prev && names.includes(prev)) return prev;
        if (preferExperiment && names.includes(preferExperiment)) return preferExperiment;
        if (names.includes('s1')) return 's1';
        return names[0] ?? '';
      });
    } catch (err) {
      setExpsError(errorMessage(err));
    } finally {
      setExpsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadExperiments();
  }, [loadExperiments]);

  // Fetch filter options whenever the selected experiment changes.
  useEffect(() => {
    if (!experiment) return undefined;
    let cancelled = false;
    setFiltersMeta(null);
    setFiltersLoading(true);
    api
      .experimentFilters(experiment)
      .then((res) => {
        if (!cancelled) setFiltersMeta(res);
      })
      .catch((err) => {
        if (!cancelled) setSummaryError(`Could not load filters: ${errorMessage(err)}`);
      })
      .finally(() => {
        if (!cancelled) setFiltersLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [experiment]);

  // Fetch summary + rows preview whenever experiment or filters change.
  useEffect(() => {
    if (!experiment) return undefined;
    let cancelled = false;
    setSummaryLoading(true);
    setSummaryError(null);
    const f = filters;
    (async () => {
      try {
        const [sum, rows] = await Promise.all([
          api.experimentSummary(experiment, f),
          api.experimentRows(experiment, f, 25, 0),
        ]);
        if (cancelled) return;
        setSummary(sum);
        setRowsPreview(rows);
      } catch (err) {
        if (!cancelled) setSummaryError(errorMessage(err));
      } finally {
        if (!cancelled) setSummaryLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [experiment, filters]);

  const handleExperimentChange = (next: string) => {
    setExperiment(next);
    setFilters({});
    setSummary(null);
    setRowsPreview(null);
    setSummaryError(null);
    setCustomMetric('');
  };

  const selectedInfo = useMemo(
    () => experiments.find((e) => e.experiment === experiment) ?? null,
    [experiments, experiment],
  );

  const availableMetrics = useMemo(() => Object.keys(summary?.metrics ?? {}), [summary]);
  const presets = useMemo(
    () => presetMetricsFor(experiment, availableMetrics),
    [experiment, availableMetrics],
  );
  const kpiMetrics = useMemo(() => {
    const out = [...presets];
    for (const m of availableMetrics) {
      if (out.length >= 8) break;
      if (!out.includes(m)) out.push(m);
    }
    return out.slice(0, 8);
  }, [presets, availableMetrics]);
  const tableMetrics = useMemo(() => {
    const out = [...presets].slice(0, 5);
    if (out.length === 0) return availableMetrics.slice(0, 6);
    return out;
  }, [presets, availableMetrics]);

  // Keep the generic metric selector pointing at an existing metric.
  useEffect(() => {
    if (!summary) return;
    setCustomMetric((prev) => {
      if (prev && availableMetrics.includes(prev)) return prev;
      return presets[0] ?? availableMetrics[0] ?? '';
    });
  }, [summary, availableMetrics, presets]);

  const presetCharts = useMemo(() => {
    if (!summary) return [];
    return presets
      .map((metric, i) => ({
        metric,
        data: buildBarData(summary.groups || [], metric),
        color: CHART_COLORS[i % CHART_COLORS.length],
      }))
      .filter((c) => c.data.length > 0);
  }, [summary, presets]);

  const customData = useMemo(() => {
    if (!summary || !customMetric) return [];
    return buildBarData(summary.groups || [], customMetric);
  }, [summary, customMetric]);

  const filterCount = activeFilterCount(filters);
  const exportCsv = experiment ? api.experimentExportUrl(experiment, 'csv', filters) : '#';
  const exportJson = experiment ? api.experimentExportUrl(experiment, 'json', filters) : '#';

  return (
    <div className="metrics-page">
      <Card
        title="Experiment outputs"
        subtitle="Batch outputs read from results/<experiment>/runs.csv by the backend — dashboard values are never recomputed or invented in the browser"
        actions={
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => void loadExperiments(experiment)}
            disabled={expsLoading}
          >
            ↻ Reload experiments
          </button>
        }
      >
        {expsError && <ErrorBox>{expsError}</ErrorBox>}
        {expsLoading && experiments.length === 0 ? (
          <div className="empty-state">
            <Spinner label="Scanning experiment outputs…" />
          </div>
        ) : experiments.length === 0 ? (
          <EmptyState>
            No experiment outputs found under <code>results/*/runs.csv</code>. Generate them with the batch runner
            (for example via the <strong>Batch Runs</strong> tab or <code>python -m src.run --config …</code>),
            then reload this page.
          </EmptyState>
        ) : (
          <>
            <div className="metrics-top-row">
              <label className="inline-field">
                <span>Experiment</span>
                <select
                  value={experiment}
                  onChange={(e) => handleExperimentChange(e.target.value)}
                  data-testid="experiment-select"
                >
                  {experiments.map((e) => (
                    <option key={e.experiment} value={e.experiment}>
                      {e.experiment} — {e.scenario} ({fmtInt(e.rows)} rows)
                    </option>
                  ))}
                </select>
              </label>
              {selectedInfo && (
                <>
                  <span className="badge badge-indigo">scenario {selectedInfo.scenario}</span>
                  <span className="badge badge-slate">{fmtInt(selectedInfo.rows)} raw rows</span>
                  <span className="badge badge-slate">{selectedInfo.columns.length} columns</span>
                </>
              )}
              <span className="badge badge-slate">{fmtInt(apiRuns)} API batch run(s) recorded</span>
            </div>
            {selectedInfo && (
              <div className="source-path">
                Source file: <code>{selectedInfo.path}</code>
              </div>
            )}
            {filtersLoading && (
              <div className="muted small">
                <Spinner label="Loading filter options…" />
              </div>
            )}
          </>
        )}
      </Card>

      {experiment && (
        <>
          <Card
            title="Filters &amp; export"
            subtitle={`Raw-data filters forwarded to the backend • ${filterSummary(filters)}`}
            actions={
              <div className="row-actions">
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  disabled={filterCount === 0}
                  onClick={() => setFilters({})}
                >
                  Clear filters{filterCount ? ` (${filterCount})` : ''}
                </button>
                <a className="btn btn-secondary btn-sm" href={exportCsv} download data-testid="export-csv">
                  ⬇ Export CSV
                </a>
                <a className="btn btn-secondary btn-sm" href={exportJson} download data-testid="export-json">
                  ⬇ Export JSON
                </a>
              </div>
            }
          >
            <FilterControls
              options={filtersMeta}
              value={filters}
              onChange={setFilters}
              disabled={summaryLoading && !filtersMeta}
            />
            <div className="field-hint">
              Exports apply the current filters to <code>results/{experiment}/runs.csv</code> and download the exact
              filtered rows from the backend.
            </div>
          </Card>

          {summaryError && <ErrorBox onDismiss={() => setSummaryError(null)}>{summaryError}</ErrorBox>}

          {!summary ? (
            <div className="card">
              <div className="empty-state">
                <Spinner label="Loading summary…" />
              </div>
            </div>
          ) : (
            <>
              <section className="metrics-section" data-testid="summary-section">
                <div className="section-heading">
                  <h2>Summary</h2>
                  <span className="muted small">
                    {fmtInt(summaryTotalRows(summary))} row(s) after filters · {summary.groups?.length ?? 0}{' '}
                    group(s) · {summaryLoading ? 'refreshing…' : 'up to date'}
                  </span>
                </div>

                {summaryTotalRows(summary) === 0 ? (
                  <EmptyState>
                    No rows match the current filters. Adjust or clear the filters above.
                  </EmptyState>
                ) : (
                  <>
                    <div className="kpi-grid kpi-grid-metrics">
                      {kpiMetrics.map((m) => {
                        const ms = summary.metrics[m];
                        return (
                          <KpiCard
                            key={m}
                            label={metricLabel(m)}
                            value={fmtNum(ms?.mean, 3)}
                            sub={`± ${fmtNum(ms?.std, 3)} std · median ${fmtNum(ms?.median, 3)} · n=${ms?.n ?? 0}`}
                            tone="blue"
                            title={m}
                          />
                        );
                      })}
                    </div>

                    <Card
                      title="Charts by group"
                      subtitle="Bars show group means, whiskers show ±1 std (both returned by the backend summary); hover for the full group label"
                    >
                      {presetCharts.length === 0 ? (
                        <EmptyState>No grouped metric values are available for this selection.</EmptyState>
                      ) : (
                        <div className="metric-charts-grid">
                          {presetCharts.map((c) => (
                            <div className="metric-chart-card" key={c.metric}>
                              <div className="metric-chart-title" title={c.metric}>
                                {metricLabel(c.metric)}
                              </div>
                              <MetricBarChart data={c.data} color={c.color} height={280} />
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="metric-explorer">
                        <div className="metric-explorer-head">
                          <div>
                            <div className="metric-chart-title">Generic metric bar chart</div>
                            <div className="muted small">
                              Any metric from the backend summary, grouped over the returned groups.
                            </div>
                          </div>
                          <label className="inline-field">
                            <span>Metric</span>
                            <select
                              value={customMetric}
                              onChange={(e) => setCustomMetric(e.target.value)}
                              data-testid="custom-metric-select"
                            >
                              {availableMetrics.map((m) => (
                                <option key={m} value={m}>
                                  {metricLabel(m)} ({m})
                                </option>
                              ))}
                            </select>
                          </label>
                        </div>
                        {customData.length === 0 ? (
                          <EmptyState>
                            {customMetric
                              ? `No group has a numeric value for ${metricLabel(customMetric)}.`
                              : 'No metrics available.'}
                          </EmptyState>
                        ) : (
                          <MetricBarChart data={customData} color="#0891b2" height={300} />
                        )}
                      </div>
                    </Card>

                    <Card
                      title="Group table"
                      subtitle="Mean ± std per group, computed by the backend over the filtered rows"
                      bodyClassName="table-card-body"
                    >
                      {(summary.groups?.length ?? 0) === 0 ? (
                        <EmptyState>The backend returned no groups for this selection.</EmptyState>
                      ) : (
                        <div className="table-scroll table-scroll-tall">
                          <table className="data-table data-table-compact" data-testid="group-table">
                            <thead>
                              <tr>
                                <th>Group</th>
                                <th>n</th>
                                {tableMetrics.map((m) => (
                                  <th key={m} title={m}>
                                    {metricLabel(m)}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {summary.groups.map((g, i) => (
                                <tr key={i}>
                                  <td>{g.label || `group ${i + 1}`}</td>
                                  <td>{g.n}</td>
                                  {tableMetrics.map((m) => {
                                    const ms = g.metrics?.[m];
                                    return (
                                      <td key={m} className="nowrap">
                                        {ms ? fmtMeanStd(ms.mean, ms.std, 3) : '—'}
                                      </td>
                                    );
                                  })}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </Card>

                    <details className="details-block details-card">
                      <summary>All summary metrics (mean, std, median, p95, n)</summary>
                      <div className="table-scroll">
                        <table className="data-table data-table-compact" data-testid="all-metrics-table">
                          <thead>
                            <tr>
                              <th>Metric</th>
                              <th>Column</th>
                              <th>mean ± std</th>
                              <th>median</th>
                              <th>p95</th>
                              <th>n</th>
                            </tr>
                          </thead>
                          <tbody>
                            {availableMetrics.map((m) => {
                              const ms = summary.metrics[m];
                              return (
                                <tr key={m}>
                                  <td>{metricLabel(m)}</td>
                                  <td className="mono">{m}</td>
                                  <td className="nowrap">{fmtMeanStd(ms?.mean, ms?.std, 4)}</td>
                                  <td>{fmtNum(ms?.median, 4)}</td>
                                  <td>{fmtNum(ms?.p95, 4)}</td>
                                  <td>{ms?.n ?? '—'}</td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </details>

                    {rowsPreview && (
                      <Card
                        title="Raw rows preview"
                        subtitle={`First ${fmtInt(rowsPreview.rows.length)} of ${fmtInt(rowsPreview.total)} filtered row(s) from results/${experiment}/runs.csv`}
                        bodyClassName="table-card-body"
                      >
                        {rowsPreview.rows.length === 0 ? (
                          <EmptyState>No rows to preview.</EmptyState>
                        ) : (
                          <div className="table-scroll">
                            <table className="data-table data-table-compact" data-testid="rows-preview-table">
                              <thead>
                                <tr>
                                  {rowsPreview.columns.map((c) => (
                                    <th key={c} title={c}>
                                      {columnLabel(c)}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {rowsPreview.rows.map((row, i) => (
                                  <tr key={i}>
                                    {rowsPreview.columns.map((c) => (
                                      <td key={c} className="nowrap">
                                        {cellText(row[c])}
                                      </td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </Card>
                    )}
                  </>
                )}
              </section>

              <CompareBuilder
                experiments={experiments}
                currentExperiment={experiment}
                currentFilters={filters}
              />
            </>
          )}
        </>
      )}
    </div>
  );
}
