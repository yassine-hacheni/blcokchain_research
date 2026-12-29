import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api, errorMessage } from '../api';
import { ErrorBox } from '../components/Common';
import { SessionView } from '../live/SessionView';
import { LiveConfigForm, type ConfigCheck } from '../live/LiveConfigForm';
import type {
  LiveSessionListItem,
  ScenarioConfig,
  ScenarioId,
  ValidationIssue,
} from '../types';
import { fmtNum, runStatusClass } from '../utils';

const IDLE_CHECK: ConfigCheck = { state: 'idle', issues: [], message: '' };

function issuesFromError(err: unknown): ValidationIssue[] | null {
  if (!(err instanceof ApiError) || err.status !== 422) return null;
  const payload = err.payload as Record<string, unknown> | null;
  const list = (payload?.detail ?? payload?.errors ?? []) as unknown;
  if (Array.isArray(list)) return list as ValidationIssue[];
  if (typeof list === 'string') return [{ msg: list }];
  return [{ msg: err.message }];
}

export function LiveSimulation() {
  const [scenario, setScenario] = useState<ScenarioId>('s1');
  const [config, setConfig] = useState<ScenarioConfig | null>(null);
  const [defaultsLoading, setDefaultsLoading] = useState(true);
  const [defaultsError, setDefaultsError] = useState<string | null>(null);
  const [check, setCheck] = useState<ConfigCheck>(IDLE_CHECK);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [sessions, setSessions] = useState<LiveSessionListItem[]>([]);
  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  // Per-scenario working copy so unsaved edits survive switching S1/S2/S3.
  const workingRef = useRef<Partial<Record<ScenarioId, ScenarioConfig>>>({});
  const autoSelectedRef = useRef(false);

  const refreshSessions = useCallback(async (): Promise<LiveSessionListItem[]> => {
    try {
      const res = await api.listLiveSessions();
      const list = res.sessions || [];
      setSessions(list);
      setSessionsError(null);
      return list;
    } catch (err) {
      setSessionsError(errorMessage(err));
      return [];
    }
  }, []);

  // Load the working config for the selected scenario (or fetch defaults once).
  useEffect(() => {
    let cancelled = false;
    const existing = workingRef.current[scenario];
    if (existing) {
      setConfig(existing);
      setCheck(IDLE_CHECK);
      setDefaultsError(null);
      setDefaultsLoading(false);
      return undefined;
    }
    setDefaultsLoading(true);
    setDefaultsError(null);
    setConfig(null);
    setCheck(IDLE_CHECK);
    api
      .defaults(scenario)
      .then((res) => {
        if (cancelled) return;
        workingRef.current[scenario] = res.config;
        setConfig(res.config);
      })
      .catch((err) => {
        if (!cancelled) setDefaultsError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setDefaultsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [scenario]);

  // List live sessions on mount (and auto-select the first one once) + poll lightly.
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      const list = await refreshSessions();
      if (!cancelled && !autoSelectedRef.current && list.length > 0) {
        autoSelectedRef.current = true;
        setActiveSessionId((prev) => prev ?? list[0].session_id);
      }
    };
    void load();
    const timer = window.setInterval(() => {
      void refreshSessions();
    }, 5000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [refreshSessions]);

  const handleScenarioChange = (next: ScenarioId) => {
    if (next === scenario) return;
    setConfig((prev) => {
      if (prev) workingRef.current[scenario] = prev;
      return prev;
    });
    setCheck(IDLE_CHECK);
    setStartError(null);
    setScenario(next);
  };

  const handleConfigChange = (next: ScenarioConfig) => {
    workingRef.current[scenario] = next;
    setConfig(next);
    setCheck((prev) => (prev.state === 'idle' ? prev : IDLE_CHECK));
    setStartError(null);
  };

  /** Validate on the backend; on success normalise + store the returned config. */
  const validateConfig = async (candidate: ScenarioConfig, apply: boolean): Promise<ScenarioConfig | null> => {
    setCheck({ state: 'idle', issues: [], message: '' });
    try {
      const res = await api.validateConfig(candidate);
      if (res.valid) {
        if (apply) {
          workingRef.current[scenario] = res.config;
          setConfig(res.config);
        }
        setCheck({
          state: 'valid',
          issues: [],
          message: 'Configuration valid (normalized by backend validation).',
        });
        return res.config;
      }
      setCheck({
        state: 'invalid',
        issues: res.errors,
        message: 'The backend rejected this configuration.',
      });
      return null;
    } catch (err) {
      setCheck({ state: 'error', issues: [], message: errorMessage(err) });
      return null;
    }
  };

  const handleValidate = (candidate: ScenarioConfig) => {
    void validateConfig(candidate, true);
  };

  const handleResetDefaults = async () => {
    setDefaultsLoading(true);
    setDefaultsError(null);
    setStartError(null);
    try {
      const res = await api.defaults(scenario);
      workingRef.current[scenario] = res.config;
      setConfig(res.config);
      setCheck(IDLE_CHECK);
    } catch (err) {
      setDefaultsError(errorMessage(err));
    } finally {
      setDefaultsLoading(false);
    }
  };

  const handleStart = async () => {
    if (!config || starting) return;
    setStarting(true);
    setStartError(null);
    try {
      // Always validate before starting: the backend rejects nothing silently.
      const normalized = await validateConfig(config, true);
      if (!normalized) {
        setStartError('Fix the configuration errors before starting a live session.');
        return;
      }
      const snap = await api.createLiveSession(normalized, true);
      workingRef.current[scenario] = normalized;
      setActiveSessionId(snap.session_id);
      autoSelectedRef.current = true;
      await refreshSessions();
    } catch (err) {
      const issues = issuesFromError(err);
      if (issues) setCheck({ state: 'invalid', issues, message: errorMessage(err) });
      setStartError(errorMessage(err));
    } finally {
      setStarting(false);
    }
  };

  const handleSessionDeleted = () => {
    setActiveSessionId(null);
    void refreshSessions();
  };

  return (
    <div className="live-layout">
      <aside className="live-sidebar">
        <LiveConfigForm
          key={scenario}
          scenario={scenario}
          config={config}
          loading={defaultsLoading}
          error={defaultsError}
          busy={starting}
          check={check}
          onScenarioChange={handleScenarioChange}
          onConfigChange={handleConfigChange}
          onValidate={handleValidate}
          onStart={handleStart}
          onResetDefaults={handleResetDefaults}
        />
      </aside>

      <main className="live-main">
        <div className="sessions-bar card">
          <div className="sessions-bar-main">
            <label className="inline-field">
              <span>Live session</span>
              <select
                value={activeSessionId ?? ''}
                onChange={(e) => setActiveSessionId(e.target.value || null)}
                data-testid="session-select"
              >
                <option value="">— none selected —</option>
                {sessions.map((s) => (
                  <option key={s.session_id} value={s.session_id}>
                    {s.session_id} · {s.scenario} · {s.status} · {fmtNum(s.time, 1)}/{fmtNum(s.duration_s, 0)} s
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => void refreshSessions()}
              title="Refresh the list of live sessions on the backend"
            >
              ↻ Refresh
            </button>
            {activeSessionId && (
              <span className={`badge ${runStatusClass(
                sessions.find((s) => s.session_id === activeSessionId)?.status,
              )}`}>
                {sessions.find((s) => s.session_id === activeSessionId)?.status ?? 'unknown'}
              </span>
            )}
          </div>
          <div className="sessions-bar-note">
            Sessions are SimPy threads held in backend memory (restarting the backend clears them).{' '}
            {sessionsError && <span className="txt-red">Session list error: {sessionsError}</span>}
          </div>
        </div>

        {startError && <ErrorBox onDismiss={() => setStartError(null)}>{startError}</ErrorBox>}

        {activeSessionId ? (
          <SessionView
            key={activeSessionId}
            sessionId={activeSessionId}
            onSessionDeleted={handleSessionDeleted}
          />
        ) : (
          <div className="card welcome-card">
            <h2>Start or select a live simulation session</h2>
            <p>
              Choose a scenario and configuration on the left, then press{' '}
              <strong>Start live session</strong>. The backend validates the configuration, launches a SimPy
              simulation thread and streams its state over Server-Sent Events; every number, event, record and
              batch shown here comes from that backend session.
            </p>
            <ul>
              <li>
                <strong>S1</strong> — statistical anchoring: gateway queue, batching, simulated ledger latency and
                failures, tamper injection and audit strategies.
              </li>
              <li>
                <strong>S2</strong> — revocation strategies (manual, periodic, reputation) against an attack
                subscenario.
              </li>
              <li>
                <strong>S3</strong> — combined anchoring and revocation with pending-record policies and a
                degrading ledger.
              </li>
            </ul>
            <p className="honest-label">
              This dashboard visualises a <strong>simulated Hyperledger-Fabric-like ledger</strong> (a simulation
              model), not a live Fabric network. A separate <code>fabric/</code> prototype exists in the repository
              and is not connected to this view.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}
