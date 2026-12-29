import { useCallback, useEffect, useState } from 'react';
import { api, errorMessage } from './api';
import { LiveSimulation } from './pages/LiveSimulation';
import { BatchRuns } from './pages/BatchRuns';
import { MetricsDashboard } from './pages/MetricsDashboard';
import { About } from './pages/About';

type TabId = 'live' | 'batch' | 'metrics' | 'about';

const TABS: { id: TabId; label: string; icon: string }[] = [
  { id: 'live', label: 'Live Simulation', icon: '◉' },
  { id: 'batch', label: 'Batch Runs', icon: '▤' },
  { id: 'metrics', label: 'Metrics Dashboard', icon: '▥' },
  { id: 'about', label: 'About / Methodology', icon: 'ⓘ' },
];

function tabFromHash(): TabId {
  const h = (typeof window !== 'undefined' ? window.location.hash : '').replace(/^#\/?/, '').toLowerCase();
  return TABS.some((t) => t.id === h) ? (h as TabId) : 'live';
}

interface HealthState {
  status: 'checking' | 'ok' | 'error';
  version?: string;
  error?: string;
}

export default function App() {
  const [tab, setTab] = useState<TabId>(() => tabFromHash());
  const [health, setHealth] = useState<HealthState>({ status: 'checking' });

  const checkHealth = useCallback(async () => {
    try {
      const res = await api.health();
      setHealth({ status: 'ok', version: res.version });
    } catch (err) {
      setHealth({ status: 'error', error: errorMessage(err) });
    }
  }, []);

  useEffect(() => {
    void checkHealth();
    const timer = window.setInterval(() => {
      void checkHealth();
    }, 20000);
    return () => window.clearInterval(timer);
  }, [checkHealth]);

  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const selectTab = (next: TabId) => {
    setTab(next);
    if (window.location.hash !== `#${next}`) {
      window.history.replaceState(null, '', `#${next}`);
    }
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            TC
          </div>
          <div className="brand-text">
            <div className="brand-title">TrustChain-IoT</div>
            <div className="brand-sub">Simulation dashboard</div>
          </div>
        </div>
        <nav className="tabs" role="tablist" aria-label="Dashboard sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              className={`tab${tab === t.id ? ' active' : ''}`}
              onClick={() => selectTab(t.id)}
              data-testid={`tab-${t.id}`}
            >
              <span className="tab-icon" aria-hidden="true">
                {t.icon}
              </span>
              {t.label}
            </button>
          ))}
        </nav>
        <div className="header-right">
          <span
            className={`badge ${
              health.status === 'ok'
                ? 'badge-green'
                : health.status === 'error'
                  ? 'badge-red'
                  : 'badge-slate'
            }`}
            title={health.status === 'error' ? health.error : 'FastAPI backend /api/health'}
            data-testid="health-badge"
          >
            {health.status === 'ok'
              ? `● Backend online${health.version ? ` · v${health.version}` : ''}`
              : health.status === 'error'
                ? '● Backend unreachable'
                : '◌ Checking backend…'}
          </span>
        </div>
      </header>

      <div className="mode-banner" role="note">
        <strong>Simulated Hyperledger-Fabric-like ledger</strong> — this dashboard visualises the SimPy simulation
        model, not a live Fabric network. A separate real Fabric prototype lives in <code>fabric/</code> and is not
        connected to this view.
      </div>

      <main className="app-main">
        {tab === 'live' && <LiveSimulation />}
        {tab === 'batch' && <BatchRuns />}
        {tab === 'metrics' && <MetricsDashboard />}
        {tab === 'about' && <About />}
      </main>

      <footer className="app-footer">
        TrustChain-IoT simulation dashboard · all numbers are produced by the FastAPI backend and its SimPy engine ·
        exports are generated server-side from the raw results
      </footer>
    </div>
  );
}
