import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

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
      validateConfig: vi.fn(),
      listLiveSessions: vi.fn(),
      createLiveSession: vi.fn(),
    },
    errorMessage: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  };
});

vi.mock('../live/SessionView', () => ({
  SessionView: ({ sessionId }: { sessionId: string }) => (
    <div data-testid="session-view-stub">{sessionId}</div>
  ),
}));

import { api } from '../api';
import type { LiveCreateResponse } from '../types';
import { LiveSimulation } from './LiveSimulation';

const S1_CONFIG = { scenario: 's1', duration_s: 60, num_devices: 4, lambda_global: 10 };
const SNAPSHOT = { session_id: 'live-1', scenario: 's1', status: 'running', time: 0 } as LiveCreateResponse;

function mockApis() {
  vi.mocked(api.defaults).mockResolvedValue({ scenario: 's1', config: S1_CONFIG });
  vi.mocked(api.validateConfig).mockResolvedValue({ valid: true, config: S1_CONFIG });
  vi.mocked(api.listLiveSessions).mockResolvedValue({ sessions: [] });
  vi.mocked(api.createLiveSession).mockResolvedValue(SNAPSHOT);
}

describe('LiveSimulation page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('loads the scenario defaults into the config form', async () => {
    mockApis();
    render(<LiveSimulation />);
    const duration = (await screen.findByTestId('cfg-duration')) as HTMLInputElement;
    expect(duration.value).toBe('60');
    expect(api.defaults).toHaveBeenCalledWith('s1');
  });

  it('shows the welcome card when no session is selected', async () => {
    mockApis();
    render(<LiveSimulation />);
    expect(await screen.findByText('Start or select a live simulation session')).toBeInTheDocument();
    expect(screen.queryByTestId('session-view-stub')).toBeNull();
  });

  it('starts a live session and mounts the session view', async () => {
    mockApis();
    render(<LiveSimulation />);
    // The start button only exists once the backend defaults have loaded.
    fireEvent.click(await screen.findByTestId('start-live-btn'));
    expect(await screen.findByTestId('session-view-stub')).toHaveTextContent('live-1');
    expect(api.createLiveSession).toHaveBeenCalledWith(S1_CONFIG, true);
  });

  it('lists backend sessions in the session select and auto-selects the first', async () => {
    mockApis();
    vi.mocked(api.listLiveSessions).mockResolvedValue({
      sessions: [
        { session_id: 'live-a', scenario: 's1', status: 'running', time: 10, duration_s: 60 },
        { session_id: 'live-b', scenario: 's2', status: 'finished', time: 60, duration_s: 60 },
      ],
    });
    render(<LiveSimulation />);
    const select = (await screen.findByTestId('session-select')) as HTMLSelectElement;
    expect(select.options).toHaveLength(3); // placeholder + 2 sessions
    expect(select.value).toBe('live-a');
    expect(screen.getByTestId('session-view-stub')).toHaveTextContent('live-a');
  });

  it('surfaces backend validation issues and blocks the start', async () => {
    mockApis();
    vi.mocked(api.validateConfig).mockResolvedValue({
      valid: false,
      errors: [{ msg: 'duration_s must be >= 1' }],
    });
    render(<LiveSimulation />);
    fireEvent.click(await screen.findByTestId('start-live-btn'));
    expect(await screen.findByText(/Fix the configuration errors/)).toBeInTheDocument();
    expect(api.createLiveSession).not.toHaveBeenCalled();
  });
});
