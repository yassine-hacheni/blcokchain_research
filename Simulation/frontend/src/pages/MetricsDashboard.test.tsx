import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// Keep page tests free of Recharts' ResponsiveContainer (needs layout in jsdom).
vi.mock('../metrics/MetricBarChart', () => ({
  MetricBarChart: ({ data }: { data: unknown[] }) => (
    <div data-testid="stub-chart" data-points={data.length} />
  ),
}));

vi.mock('../api', () => {
  class ApiError extends Error {
    status: number;
    payload: unknown;
    constructor(status: number, message: string, payload?: unknown) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.payload = payload;
    }
  }
  const filtersToSpec = (experiment: string, filters: Record<string, unknown>) => {
    const spec: Record<string, unknown> = { experiment };
    for (const [k, v] of Object.entries(filters)) {
      if (v === undefined || v === null || v === '') continue;
      if (k === 'seed') {
        const n = Number(v);
        if (Number.isFinite(n)) spec.seed = n;
      } else {
        spec[k] = v;
      }
    }
    return spec;
  };
  return {
    ApiError,
    errorMessage: (e: unknown) => (e instanceof Error ? e.message : String(e)),
    filtersToSpec,
    api: {
      listExperiments: vi.fn(),
      experimentFilters: vi.fn(),
      experimentSummary: vi.fn(),
      experimentRows: vi.fn(),
      compare: vi.fn(),
      experimentExportUrl: (experiment: string, format: string, _filters: unknown) =>
        `/api/experiments/${experiment}/export?format=${format}`,
    },
  };
});

import { api } from '../api';
import { MetricsDashboard } from './MetricsDashboard';

const S1 = {
  experiment: 's1',
  path: 'results/s1/runs.csv',
  scenario: 's1',
  rows: 30,
  columns: ['batch_size', 'throughput_rec_s'],
};
const S2 = { ...S1, experiment: 's2', path: 'results/s2/runs.csv', scenario: 's2' };

const SUMMARY = {
  experiment: 's1',
  total_rows: 30,
  metrics: {
    throughput_rec_s: { mean: 98, std: 3, median: 98.1, p95: 101, n: 30 },
    detection_rate: { mean: 1, std: 0, median: 1, p95: 1, n: 30 },
  },
  groups: [
    {
      label: 'B=1',
      key: { batch_size: 1 },
      n: 15,
      metrics: { throughput_rec_s: { mean: 95, std: 2, median: 95, p95: 99, n: 15 } },
    },
    {
      label: 'B=10',
      key: { batch_size: 10 },
      n: 15,
      metrics: { throughput_rec_s: { mean: 101, std: 4, median: 100, p95: 105, n: 15 } },
    },
  ],
};

const ROWS = {
  total: 30,
  columns: ['seed', 'throughput_rec_s'],
  rows: [
    { seed: 0, throughput_rec_s: 97 },
    { seed: 1, throughput_rec_s: 99 },
  ],
};

function mockDashboardData() {
  vi.mocked(api.listExperiments).mockResolvedValue({ experiments: [S1, S2], api_runs: 2 });
  vi.mocked(api.experimentFilters).mockResolvedValue({ strategies: ['hybrid'] });
  vi.mocked(api.experimentSummary).mockResolvedValue(SUMMARY);
  vi.mocked(api.experimentRows).mockResolvedValue(ROWS);
  vi.mocked(api.compare).mockResolvedValue({
    comparisons: [
      {
        spec: { experiment: 's1' },
        experiment: 's1',
        total_rows: 30,
        metrics: SUMMARY.metrics,
        groups: SUMMARY.groups,
      },
    ],
  });
}

describe('MetricsDashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('lists experiments and shows the summary, group table and row preview', async () => {
    mockDashboardData();
    render(<MetricsDashboard />);

    const select = (await screen.findByTestId('experiment-select')) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(['s1', 's2']);

    const section = await screen.findByTestId('summary-section');
    expect(section).toBeInTheDocument();
    // The label appears on the KPI card, the chart title and the group-table
    // header (all inside the summary section).
    expect(within(section).getAllByText('Throughput (rec/s)').length).toBeGreaterThan(0);
    // Group table shows one row per backend group.
    const groupTable = screen.getByTestId('group-table');
    expect(groupTable).toBeInTheDocument();
    expect(withinRows(groupTable)).toContain('B=1');
    expect(withinRows(groupTable)).toContain('B=10');
    // Raw rows preview table renders the returned columns.
    expect(screen.getByTestId('rows-preview-table')).toBeInTheDocument();
    // Export links exist for the current experiment.
    expect(screen.getByTestId('export-csv')).toHaveAttribute(
      'href',
      expect.stringContaining('/api/experiments/s1/export'),
    );
  });

  it('shows an empty state when the backend reports no experiment outputs', async () => {
    vi.mocked(api.listExperiments).mockResolvedValue({ experiments: [], api_runs: 0 });
    render(<MetricsDashboard />);
    expect(await screen.findByText(/No experiment outputs found/)).toBeInTheDocument();
    expect(screen.queryByTestId('summary-section')).toBeNull();
  });

  it('reports backend errors instead of crashing', async () => {
    vi.mocked(api.listExperiments).mockRejectedValue(new Error('disk missing'));
    render(<MetricsDashboard />);
    expect(await screen.findByRole('alert')).toHaveTextContent('disk missing');
  });

  it('runs the compare builder against the mocked /compare endpoint', async () => {
    mockDashboardData();
    render(<MetricsDashboard />);
    await screen.findByTestId('summary-section');
    fireEvent.click(screen.getByTestId('compare-run'));
    expect(await screen.findByTestId('compare-results')).toBeInTheDocument();
    const table = screen.getByTestId('compare-table');
    expect(table).toBeInTheDocument();
    expect(api.compare).toHaveBeenCalledTimes(1);
    expect(api.compare).toHaveBeenCalledWith([{ experiment: 's1' }]);
  });

  it('applies a filter select and forwards it to the backend', async () => {
    mockDashboardData();
    vi.mocked(api.experimentFilters).mockResolvedValue({ strategies: ['hybrid', 'periodic_full'] });
    render(<MetricsDashboard />);
    await screen.findByTestId('summary-section');

    fireEvent.change(screen.getByTestId('filter-strategy'), { target: { value: 'periodic_full' } });
    await vi.waitFor(() => {
      expect(api.experimentSummary).toHaveBeenLastCalledWith('s1', { strategy: 'periodic_full' });
    });
  });
});

function withinRows(table: HTMLElement): string {
  return Array.from(table.querySelectorAll('tbody tr td:first-child'))
    .map((td) => td.textContent)
    .join(' | ');
}
