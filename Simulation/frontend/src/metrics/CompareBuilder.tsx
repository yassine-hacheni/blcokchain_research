import { useEffect, useMemo, useRef, useState } from 'react';
import { api, errorMessage, filtersToSpec } from '../api';
import { Card, EmptyState, ErrorBox, Spinner } from '../components/Common';
import type {
  CompareResponse,
  CompareSpec,
  ExperimentFilters,
  ExperimentInfo,
  FilterOptions,
} from '../types';
import { CHART_COLORS, fmtInt, fmtMeanStd, fmtNum, metricLabel } from '../utils';
import { MetricBarChart, type BarDatum } from './MetricBarChart';
import { FilterControls } from './FilterControls';
import { filterSummary } from './filters';

interface DraftSpec {
  id: number;
  experiment: string;
  filters: ExperimentFilters;
}

interface Props {
  experiments: ExperimentInfo[];
  currentExperiment: string;
  currentFilters: ExperimentFilters;
}

function specLabel(spec: CompareSpec, index: number): string {
  const parts: string[] = [`#${index + 1} ${spec.experiment}`];
  const entries: string[] = [];
  for (const [k, v] of Object.entries(spec)) {
    if (k === 'experiment' || v === null || v === undefined || v === '') continue;
    entries.push(`${k}=${v}`);
  }
  if (entries.length) parts.push(entries.join(', '));
  return parts.join(' · ');
}

function unionMetrics(res: CompareResponse | null): string[] {
  if (!res) return [];
  const out: string[] = [];
  for (const comp of res.comparisons || []) {
    for (const m of Object.keys(comp.metrics || {})) {
      if (!out.includes(m)) out.push(m);
    }
  }
  return out;
}

export function CompareBuilder({ experiments, currentExperiment, currentFilters }: Props) {
  const [specs, setSpecs] = useState<DraftSpec[]>([]);
  const [optionsByExp, setOptionsByExp] = useState<Record<string, FilterOptions>>({});
  const [optionsErrors, setOptionsErrors] = useState<Record<string, string>>({});
  const [comparing, setComparing] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [metric, setMetric] = useState<string>('');

  const nextIdRef = useRef(1);
  const loadingRef = useRef<Set<string>>(new Set());
  const initializedRef = useRef(false);
  const specsRef = useRef<DraftSpec[]>([]);
  specsRef.current = specs;

  const experimentNames = useMemo(() => experiments.map((e) => e.experiment), [experiments]);

  const ensureOptions = (exp: string) => {
    if (!exp || loadingRef.current.has(exp) || optionsByExp[exp] !== undefined) return;
    loadingRef.current.add(exp);
    api
      .experimentFilters(exp)
      .then((res) => {
        setOptionsByExp((prev) => ({ ...prev, [exp]: res }));
      })
      .catch((err) => {
        setOptionsErrors((prev) => ({ ...prev, [exp]: errorMessage(err) }));
        setOptionsByExp((prev) => ({ ...prev, [exp]: {} }));
      })
      .finally(() => {
        loadingRef.current.delete(exp);
      });
  };

  // Seed the builder with the current dashboard view once experiments are known.
  useEffect(() => {
    if (initializedRef.current || experiments.length === 0) return;
    initializedRef.current = true;
    const exp = experimentNames.includes(currentExperiment) ? currentExperiment : experimentNames[0];
    setSpecs([{ id: nextIdRef.current++, experiment: exp, filters: { ...currentFilters } }]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [experiments, currentExperiment, experimentNames, currentFilters]);

  // Fetch filter options for every experiment referenced by a spec.
  useEffect(() => {
    for (const s of specs) ensureOptions(s.experiment);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [specs, optionsByExp]);

  const addSpec = (copyCurrent: boolean) => {
    const exp = copyCurrent && experimentNames.includes(currentExperiment)
      ? currentExperiment
      : experimentNames[0] ?? '';
    const filters = copyCurrent ? { ...currentFilters } : {};
    setSpecs((prev) => [...prev, { id: nextIdRef.current++, experiment: exp, filters }]);
  };

  const updateSpec = (id: number, patch: Partial<DraftSpec>) => {
    setSpecs((prev) => prev.map((s) => (s.id === id ? { ...s, ...patch } : s)));
  };

  const removeSpec = (id: number) => {
    setSpecs((prev) => prev.filter((s) => s.id !== id));
  };

  const runCompare = async () => {
    const valid = specsRef.current.filter((s) => s.experiment);
    if (!valid.length) {
      setCompareError('Add at least one comparison spec first.');
      return;
    }
    setComparing(true);
    setCompareError(null);
    try {
      const specsPayload: CompareSpec[] = valid.map((s) => filtersToSpec(s.experiment, s.filters));
      const res = await api.compare(specsPayload);
      setResult(res);
      const metrics = unionMetrics(res);
      setMetric((prev) => {
        if (prev && metrics.includes(prev)) return prev;
        const preferred = metrics.find((m) =>
          ['throughput_rec_s', 'detection_rate', 'damage_window_s', 'ledger_commit_latency_median_s'].includes(m),
        );
        return preferred ?? metrics[0] ?? '';
      });
    } catch (err) {
      setCompareError(errorMessage(err));
    } finally {
      setComparing(false);
    }
  };

  const metricsUnion = useMemo(() => unionMetrics(result), [result]);

  const chartData = useMemo<BarDatum[]>(() => {
    if (!result || !metric) return [];
    const out: BarDatum[] = [];
    (result.comparisons || []).forEach((comp, i) => {
      const ms = comp.metrics?.[metric];
      if (!ms || typeof ms.mean !== 'number' || !Number.isFinite(ms.mean)) return;
      const label = specLabel(comp.spec ?? { experiment: comp.experiment }, i);
      out.push({
        name: `#${i + 1} ${(comp.spec ?? comp).experiment ?? ''}`,
        full: `${label} · n=${comp.total_rows} rows`,
        mean: ms.mean,
        std: typeof ms.std === 'number' && Number.isFinite(ms.std) ? ms.std : 0,
        n: comp.total_rows,
        median: typeof ms.median === 'number' && Number.isFinite(ms.median) ? ms.median : null,
        p95: typeof ms.p95 === 'number' && Number.isFinite(ms.p95) ? ms.p95 : null,
      });
    });
    return out;
  }, [result, metric]);

  if (experiments.length === 0) {
    return null;
  }

  return (
    <Card
      title="Compare experiments"
      subtitle="Side-by-side summary of multiple experiment + filter specs via POST /api/compare"
      actions={
        <div className="row-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => addSpec(true)}>
            + Add current view
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => addSpec(false)}>
            + Add spec
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => void runCompare()}
            disabled={comparing || specs.length === 0}
            data-testid="compare-run"
          >
            {comparing ? 'Comparing…' : 'Compare'}
          </button>
        </div>
      }
    >
      {specs.length === 0 ? (
        <EmptyState>No specs yet. Add one with “Add current view” or “Add spec”.</EmptyState>
      ) : (
        <div className="compare-specs">
          {specs.map((spec, i) => {
            const opts = optionsByExp[spec.experiment];
            const optError = optionsErrors[spec.experiment];
            return (
              <div className="compare-spec" key={spec.id}>
                <div className="compare-spec-head">
                  <span className="compare-spec-num">#{i + 1}</span>
                  <label className="inline-field">
                    <span>Experiment</span>
                    <select
                      value={spec.experiment}
                      onChange={(e) =>
                        updateSpec(spec.id, { experiment: e.target.value, filters: {} })
                      }
                      data-testid={`compare-exp-${i}`}
                    >
                      {experimentNames.map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <span className="muted small">{filterSummary(spec.filters)}</span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-xs"
                    onClick={() => removeSpec(spec.id)}
                    aria-label={`Remove spec ${i + 1}`}
                  >
                    ✕ Remove
                  </button>
                </div>
                {optError ? (
                  <div className="inline-error">Could not load filters: {optError}</div>
                ) : !opts ? (
                  <Spinner label="Loading filter options…" />
                ) : (
                  <FilterControls
                    options={opts}
                    value={spec.filters}
                    onChange={(next) => updateSpec(spec.id, { filters: next })}
                    compact
                    idPrefix={`compare-${i}-filter`}
                  />
                )}
              </div>
            );
          })}
        </div>
      )}

      {compareError && <ErrorBox onDismiss={() => setCompareError(null)}>{compareError}</ErrorBox>}

      {result && (
        <div className="compare-results" data-testid="compare-results">
          {result.comparisons.length === 0 ? (
            <EmptyState>The backend returned no comparisons.</EmptyState>
          ) : (
            <>
              <div className="detail-section-title">Side-by-side metrics (mean ± std)</div>
              <div className="table-scroll">
                <table className="data-table data-table-compact" data-testid="compare-table">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      {result.comparisons.map((comp, i) => (
                        <th key={i}>
                          <div>{specLabel(comp.spec ?? { experiment: comp.experiment }, i)}</div>
                          <div className="muted small">{fmtInt(comp.total_rows)} row(s)</div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {metricsUnion.map((m) => (
                      <tr key={m}>
                        <td title={m}>{metricLabel(m)}</td>
                        {result.comparisons.map((comp, i) => {
                          const ms = comp.metrics?.[m];
                          return (
                            <td key={i} className="nowrap">
                              {ms ? fmtMeanStd(ms.mean, ms.std, 3) : '—'}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="detail-section-title">Chart over comparison specs</div>
              {metricsUnion.length === 0 ? (
                <EmptyState>No numeric metrics returned for these specs.</EmptyState>
              ) : (
                <>
                  <label className="inline-field">
                    <span>Metric</span>
                    <select
                      value={metric}
                      onChange={(e) => setMetric(e.target.value)}
                      data-testid="compare-metric"
                    >
                      {metricsUnion.map((m) => (
                        <option key={m} value={m}>
                          {metricLabel(m)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {chartData.length === 0 ? (
                    <EmptyState>No comparison has a value for {metricLabel(metric)}.</EmptyState>
                  ) : (
                    <MetricBarChart data={chartData} color={CHART_COLORS[4]} height={280} />
                  )}
                </>
              )}
            </>
          )}
        </div>
      )}
    </Card>
  );
}

/** Small helper used in CompareBuilder labels (kept for potential reuse). */
export function formatCompareValue(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return fmtNum(v, 3);
  return String(v);
}
