import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { RunDetail, RunSummary } from '../types';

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
  return {
    ApiError,
    api: {
      defaults: vi.fn(),
      listRuns: vi.fn(),
      getRun: vi.fn(),
      getRunResults: vi.fn(),
      validateConfig: vi.fn(),
      createRun: vi.fn(),
      cancelRun: vi.fn(),
      deleteRun: vi.fn(),
      runExportUrl: (id: string, format: 'csv' | 'json') => `/api/runs/${id}/export?format=${format}`,
    },
    errorMessage: (e: unknown) => (e instanceof Error ? e.message : String(e)),
    isRunActive: (run: { status?: string } | null | undefined) =>
      !!run && ['queued', 'pending', 'running', 'starting'].includes(String(run.status).toLowerCase()),
  };
});

import { api } from '../api';
import { BatchRuns } from './BatchRuns';

const CONFIG = { scenario: 's1', duration_s: 60, seeds: [0, 1] };
const RUNNING: RunSummary = {
  id: 'r1',
  scenario: 's1',
  status: 'running',
  created_at: '2026-01-01T00:00:00Z',
  total_runs: 2,
  completed_runs: 1,
  progress: 0.5,
};
const COMPLETED: RunSummary = {
  id: 'r2',
  scenario: 's2',
  status: 'completed',
  created_at: '2026-01-01T01:00:00Z',
  total_runs: 2,
  completed_runs: 2,
  progress: 1,
};
const COMPLETED_DETAIL: RunDetail = {
  ...COMPLETED,
  log_tail: 'all runs done',
};

function mockApis() {
  vi.mocked(api.defaults).mockResolvedValue({ scenario: 's1', config: CONFIG });
  vi.mocked(api.listRuns).mockResolvedValue({ runs: [RUNNING, COMPLETED] });
  vi.mocked(api.getRun).mockImplementation(async (id: string) =>
    id === 'r2' ? COMPLETED_DETAIL : ({ ...RUNNING, log_tail: null } as RunDetail),
  );
  vi.mocked(api.getRunResults).mockResolvedValue({
    ...COMPLETED_DETAIL,
    rows: [
      { seed: 0, throughput_rec_s: 95 },
      { seed: 1, throughput_rec_s: 99 },
    ],
    columns: ['seed', 'throughput_rec_s'],
  });
  vi.mocked(api.validateConfig).mockResolvedValue({ valid: true, config: CONFIG });
  vi.mocked(api.createRun).mockResolvedValue({
    run_id: 'r3',
    status: 'queued',
    scenario: 's1',
    total_runs: 2,
    config_path: 'results/api/runs/r3',
  });
}

describe('BatchRuns page', () => {
  // The module-level vi.fn() spies accumulate calls across tests in this file.
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('pre-fills the config textarea from the backend defaults', async () => {
    mockApis();
    render(<BatchRuns />);
    const textarea = (await screen.findByTestId('batch-config-textarea')) as HTMLTextAreaElement;
    expect(JSON.parse(textarea.value)).toEqual(CONFIG);
  });

  it('renders one row per backend run with its status', async () => {
    mockApis();
    render(<BatchRuns />);
    const table = await screen.findByTestId('runs-table');
    const rows = within(table).getAllByRole('row');
    expect(rows).toHaveLength(3); // header + 2 runs
    expect(rows[1]).toHaveTextContent('r1');
    expect(rows[1]).toHaveTextContent('running');
    expect(rows[2]).toHaveTextContent('completed');
  });

  it('shows detail and result rows when a completed run is selected', async () => {
    mockApis();
    render(<BatchRuns />);
    fireEvent.click(await screen.findByTestId('run-row-r2'));
    expect(await screen.findByTestId('run-log-tail')).toHaveTextContent('all runs done');
    // Result rows only load during the 1.5 s poller, so give it time to tick.
    const resultsTable = await screen.findByTestId('run-results-table', undefined, { timeout: 4000 });
    expect(within(resultsTable).getByText('throughput_rec_s')).toBeInTheDocument();
  });

  it('submits a validated run through the backend', async () => {
    mockApis();
    render(<BatchRuns />);
    await vi.waitFor(() => {
      const ta = screen.getByTestId('batch-config-textarea') as HTMLTextAreaElement;
      expect(JSON.parse(ta.value)).toEqual(CONFIG);
    });
    fireEvent.click(screen.getByTestId('batch-submit'));
    const notice = await screen.findByText(/Run r3 queued/);
    expect(notice).toBeInTheDocument();
    expect(api.createRun).toHaveBeenCalledWith(CONFIG, 2);
  });

  it('blocks submission when backend validation fails', async () => {
    mockApis();
    vi.mocked(api.validateConfig).mockResolvedValue({
      valid: false,
      errors: [{ msg: 'duration_s must be >= 10' }],
    });
    render(<BatchRuns />);
    // Wait until the defaults have pre-filled the textarea, so the click hits
    // backend validation (not a JSON parse error on the empty draft).
    await vi.waitFor(() => {
      const ta = screen.getByTestId('batch-config-textarea') as HTMLTextAreaElement;
      expect(JSON.parse(ta.value)).toEqual(CONFIG);
    });
    fireEvent.click(screen.getByTestId('batch-submit'));
    expect(await screen.findByText(/duration_s must be >= 10/)).toBeInTheDocument();
    expect(screen.getByText(/Configuration did not pass backend validation/)).toBeInTheDocument();
    expect(api.createRun).not.toHaveBeenCalled();
  });
});
