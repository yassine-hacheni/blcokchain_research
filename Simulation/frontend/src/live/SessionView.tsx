import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api, errorMessage } from '../api';
import { Badge, Card, EmptyState, ErrorBox, KpiCard, Spinner } from '../components/Common';
import type {
  InspectorTarget,
  LiveEvent,
  LiveRecord,
  LiveSnapshot,
  LiveTimeseries,
  RecordStatus,
} from '../types';
import {
  LIVE_EVENT_TYPES,
  LIVE_SPEED_PRESETS,
  batchStatusClass,
  clamp,
  fmtInt,
  fmtNum,
  fmtSpeed,
  isTerminalStatus,
  nearestSpeedIndex,
  recordStatusClass,
  sessionStatusClass,
  shortHash,
  truncate,
} from '../utils';
import { ArchitectureDiagram } from './ArchitectureDiagram';
import { EventFeed } from './EventFeed';
import { Inspector } from './Inspector';
import { LiveCharts } from './LiveCharts';

interface Props {
  sessionId: string;
  /** Called after the session was deleted on the backend. */
  onSessionDeleted: () => void;
}

type ConnectionMode = 'connecting' | 'sse' | 'polling' | 'closed';

interface RecordsState {
  total: number;
  records: LiveRecord[];
  loading: boolean;
}

const REFRESH_MS = 350;
const FLUSH_MS = 140;
const HISTORY_CAP = 800;
const RECORDS_PAGE_SIZE = 200;
const BATCH_TABLE_LIMIT = 30;

const ACTIVITY_MAP: Record<string, string[]> = {
  record_enqueued: ['enqueue'],
  record_dequeued: ['dequeue'],
  record_processed: ['dequeue', 'decision'],
  record_accepted: ['decision'],
  record_rejected: ['decision'],
  queue_overflow: ['overflow'],
  record_dropped: ['overflow'],
  batch_sealed: ['seal'],
  anchor_committed: ['commit'],
  audit_completed: ['audit'],
  tamper_injected: ['tamper'],
  tamper_detected: ['detect'],
  device_compromised: ['compromise'],
  malicious_record_emitted: ['compromise'],
  manual_alert: ['compromise'],
  device_revoked: ['revoke'],
  revocation_policy_applied: ['revoke'],
  pending_records_rejected: ['revoke'],
};

function mergeEvents(prev: LiveEvent[], incoming: LiveEvent[]): LiveEvent[] {
  if (!incoming.length) return prev;
  const existing = new Set(prev.map((e) => e.index));
  const fresh = incoming.filter((e) => !existing.has(e.index));
  if (!fresh.length) return prev;
  const merged = prev.concat(fresh).sort((a, b) => a.index - b.index);
  return merged.length > HISTORY_CAP ? merged.slice(merged.length - HISTORY_CAP) : merged;
}

const RECORD_STATUSES: RecordStatus[] = [
  'Pending',
  'Accepted',
  'Rejected',
  'Anchored',
  'Tampered',
  'Detected',
];

export function SessionView({ sessionId, onSessionDeleted }: Props) {
  const [nonce, setNonce] = useState(0);
  const [snapshot, setSnapshot] = useState<LiveSnapshot | null>(null);
  const [timeseries, setTimeseries] = useState<LiveTimeseries | null>(null);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [connection, setConnection] = useState<ConnectionMode>('connecting');
  const [fatalError, setFatalError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [recordsData, setRecordsData] = useState<RecordsState>({ total: 0, records: [], loading: false });
  const [recordFilter, setRecordFilter] = useState<{ device_id: string; status: string }>({
    device_id: '',
    status: '',
  });
  const [inspector, setInspector] = useState<InspectorTarget | null>(null);
  const [speedIdx, setSpeedIdx] = useState<number>(() => nearestSpeedIndex(5));
  const [refreshCount, setRefreshCount] = useState(0);

  const refreshRef = useRef<() => void>(() => {});
  const recordFilterRef = useRef({ device_id: '', status: '' });
  const activityRef = useRef<Record<string, number>>({});
  const speedInitRef = useRef(false);
  const speedTimerRef = useRef<number | null>(null);

  // Reset per-session UI state when selecting another session or resetting this one.
  useEffect(() => {
    setInspector(null);
    setActionError(null);
    setFatalError(null);
    speedInitRef.current = false;
  }, [sessionId, nonce]);

  useEffect(() => () => {
    if (speedTimerRef.current !== null) window.clearTimeout(speedTimerRef.current);
  }, []);

  // ------------------------------------------------------- stream + polling
  useEffect(() => {
    let disposed = false;
    let es: EventSource | null = null;
    let refreshTimer: number | null = null;
    let flushTimer: number | null = null;
    let pollTimer: number | null = null;
    let polling = false;
    let terminal = false;
    let lastIndex = -1;
    let pending: LiveEvent[] = [];
    let refreshCountLocal = 0;
    const seen = new Set<number>();

    setSnapshot(null);
    setTimeseries(null);
    setEvents([]);
    setRecordsData({ total: 0, records: [], loading: false });
    setConnection('connecting');
    setFatalError(null);
    setActionError(null);
    setInspector(null);
    setRecordFilter({ device_id: '', status: '' });
    recordFilterRef.current = { device_id: '', status: '' };
    activityRef.current = {};

    const closeStream = () => {
      if (es) {
        es.close();
        es = null;
      }
      if (refreshTimer !== null) {
        window.clearTimeout(refreshTimer);
        refreshTimer = null;
      }
      if (flushTimer !== null) {
        window.clearTimeout(flushTimer);
        flushTimer = null;
      }
      if (pollTimer !== null) {
        window.clearTimeout(pollTimer);
        pollTimer = null;
      }
    };

    const markActivity = (ev: LiveEvent) => {
      const keys = ACTIVITY_MAP[ev.type];
      if (!keys) return;
      const now = Date.now();
      for (const k of keys) activityRef.current[k] = now;
    };

    const flushPending = () => {
      if (disposed || !pending.length) return;
      const batch = pending;
      pending = [];
      setEvents((prev) => mergeEvents(prev, batch));
    };

    const fetchRecords = async () => {
      const filter = { ...recordFilterRef.current };
      try {
        const first = await api.getLiveRecords(sessionId, {
          device_id: filter.device_id,
          status: filter.status,
          limit: RECORDS_PAGE_SIZE,
          offset: 0,
        });
        if (disposed) return;
        let rows = first.records || [];
        if (first.total > RECORDS_PAGE_SIZE) {
          // The backend returns records in creation order: request the most recent page.
          const tail = await api.getLiveRecords(sessionId, {
            device_id: filter.device_id,
            status: filter.status,
            limit: RECORDS_PAGE_SIZE,
            offset: first.total - RECORDS_PAGE_SIZE,
          });
          if (disposed) return;
          rows = tail.records || rows;
        }
        const current = recordFilterRef.current;
        if (current.device_id !== filter.device_id || current.status !== filter.status) return;
        setRecordsData({ total: first.total, records: rows, loading: false });
      } catch {
        if (!disposed) setRecordsData((prev) => ({ ...prev, loading: false }));
      }
    };

    const applySnapshot = (snap: LiveSnapshot) => {
      setSnapshot(snap);
      if (!speedInitRef.current) {
        speedInitRef.current = true;
        setSpeedIdx(nearestSpeedIndex(snap.speed));
      }
      refreshCountLocal += 1;
      setRefreshCount(refreshCountLocal);
    };

    const refreshNow = async (): Promise<void> => {
      if (disposed) return;
      try {
        const [snap, ts] = await Promise.all([
          api.getLiveSession(sessionId),
          api.getLiveTimeseries(sessionId),
        ]);
        if (disposed) return;
        applySnapshot(snap);
        setTimeseries(ts);
        flushPending();
        void fetchRecords();
        if (isTerminalStatus(snap.status)) {
          terminal = true;
        }
      } catch (err) {
        if (disposed) return;
        if (err instanceof ApiError && err.status === 404) {
          terminal = true;
          closeStream();
          setConnection('closed');
          setFatalError('This session no longer exists on the backend.');
        }
      }
    };

    const scheduleRefresh = () => {
      if (disposed || refreshTimer !== null) return;
      refreshTimer = window.setTimeout(() => {
        refreshTimer = null;
        void refreshNow();
      }, REFRESH_MS);
    };

    const scheduleFlush = () => {
      if (disposed || flushTimer !== null) return;
      flushTimer = window.setTimeout(() => {
        flushTimer = null;
        flushPending();
      }, FLUSH_MS);
    };

    const handleIncoming = (ev: LiveEvent | null | undefined) => {
      if (disposed || !ev || typeof ev.index !== 'number' || typeof ev.type !== 'string') return;
      if (seen.has(ev.index)) return;
      seen.add(ev.index);
      if (ev.index > lastIndex) lastIndex = ev.index;
      markActivity(ev);
      pending.push(ev);
      scheduleFlush();
      scheduleRefresh();
    };

    const startPolling = () => {
      if (disposed || terminal || polling) return;
      polling = true;
      setConnection('polling');
      const tick = async () => {
        if (disposed || terminal) return;
        try {
          const [snap, evRes] = await Promise.all([
            api.getLiveSession(sessionId),
            api.getLiveEvents(sessionId, Math.max(0, lastIndex + 1), 500),
          ]);
          if (disposed) return;
          applySnapshot(snap);
          setConnection('polling');
          const evs = evRes.events || [];
          if (evs.length) {
            evs.forEach((ev) => handleIncoming(ev));
            lastIndex = Math.max(lastIndex, Number(evRes.last_index ?? -1), ...evs.map((e) => e.index));
            scheduleRefresh();
          }
          if (isTerminalStatus(snap.status)) {
            terminal = true;
            polling = false;
            setConnection('closed');
            await refreshNow();
            return;
          }
        } catch (err) {
          if (disposed) return;
          if (err instanceof ApiError && err.status === 404) {
            terminal = true;
            polling = false;
            setConnection('closed');
            setFatalError('This session no longer exists on the backend.');
            return;
          }
        }
        if (!disposed && !terminal) {
          pollTimer = window.setTimeout(() => {
            void tick();
          }, 900);
        }
      };
      void tick();
    };

    const connectSse = () => {
      if (disposed || terminal) return;
      try {
        setConnection('sse');
        es = new EventSource(api.liveStreamUrl(sessionId, lastIndex + 1));
      } catch {
        startPolling();
        return;
      }
      es.addEventListener('snapshot', (msg) => {
        if (disposed) return;
        try {
          const snap = JSON.parse((msg as MessageEvent).data) as LiveSnapshot;
          applySnapshot(snap);
          if (isTerminalStatus(snap.status)) {
            terminal = true;
            if (es) {
              es.close();
              es = null;
            }
            setConnection('closed');
            void refreshNow();
          }
        } catch {
          /* ignore malformed frame */
        }
      });
      for (const type of LIVE_EVENT_TYPES) {
        es.addEventListener(type, (msg) => {
          if (disposed) return;
          try {
            handleIncoming(JSON.parse((msg as MessageEvent).data) as LiveEvent);
          } catch {
            /* ignore malformed frame */
          }
        });
      }
      es.onerror = () => {
        if (disposed || terminal) return;
        if (es) {
          es.close();
          es = null;
        }
        // EventSource failed: fall back to polling the snapshot + event endpoints.
        startPolling();
      };
    };

    refreshRef.current = () => {
      void refreshNow();
    };

    const init = async () => {
      try {
        const [snap, ts, evRes] = await Promise.all([
          api.getLiveSession(sessionId),
          api.getLiveTimeseries(sessionId),
          api.getLiveEvents(sessionId, -1, 500),
        ]);
        if (disposed) return;
        applySnapshot(snap);
        setTimeseries(ts);
        const initial = evRes.events || [];
        initial.forEach((ev) => seen.add(ev.index));
        lastIndex = Math.max(-1, Number(evRes.last_index ?? -1), ...initial.map((ev) => ev.index));
        setEvents(mergeEvents([], initial));
        void fetchRecords();
        if (isTerminalStatus(snap.status)) {
          terminal = true;
          setConnection('closed');
          return;
        }
        connectSse();
      } catch (err) {
        if (disposed) return;
        setFatalError(errorMessage(err));
        setConnection('closed');
      }
    };
    void init();

    return () => {
      disposed = true;
      closeStream();
      if (es) {
        es.close();
        es = null;
      }
      refreshRef.current = () => {};
    };
    // Re-run when the selected session changes or after a reset.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, nonce]);

  // -------------------------------------------------------------- actions ---
  const runAction = async (label: string, fn: () => Promise<unknown>, refreshAfter = true) => {
    setBusyAction(label);
    setActionError(null);
    try {
      await fn();
      if (refreshAfter) refreshRef.current();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handlePause = () => runAction('pause', () => api.livePause(sessionId));
  const handleResume = () => runAction('resume', () => api.liveResume(sessionId));
  const handleStep = (n: number) =>
    runAction('step', async () => {
      await api.liveStep(sessionId, n);
      window.setTimeout(() => refreshRef.current(), 220);
    });
  const handleReset = () =>
    runAction(
      'reset',
      async () => {
        await api.liveReset(sessionId);
        setNonce((n) => n + 1);
      },
      false,
    );
  const handleDelete = () =>
    runAction(
      'delete',
      async () => {
        await api.deleteLiveSession(sessionId);
        onSessionDeleted();
      },
      false,
    );

  const handleSpeedChange = (idx: number) => {
    setSpeedIdx(idx);
    const speed = LIVE_SPEED_PRESETS[idx];
    if (speedTimerRef.current !== null) window.clearTimeout(speedTimerRef.current);
    speedTimerRef.current = window.setTimeout(async () => {
      speedTimerRef.current = null;
      try {
        await api.liveSpeed(sessionId, speed);
        refreshRef.current();
      } catch (err) {
        setActionError(errorMessage(err));
      }
    }, 250);
  };

  const updateRecordFilter = (patch: Partial<{ device_id: string; status: string }>) => {
    const next = { ...recordFilter, ...patch };
    setRecordFilter(next);
    recordFilterRef.current = next;
    setRecordsData((prev) => ({ ...prev, loading: true }));
    refreshRef.current();
  };

  const handleInspect = useCallback((target: InspectorTarget) => {
    setInspector(target);
  }, []);

  // -------------------------------------------------------------- derived ---
  const batchesDesc = useMemo(
    () => [...(snapshot?.batches ?? [])].sort((a, b) => b.seq - a.seq).slice(0, BATCH_TABLE_LIMIT),
    [snapshot?.batches],
  );
  const recordsDesc = useMemo(() => [...recordsData.records].reverse(), [recordsData.records]);

  if (fatalError && !snapshot) {
    return (
      <div className="session-view">
        <ErrorBox>{fatalError}</ErrorBox>
      </div>
    );
  }

  if (!snapshot) {
    return (
      <div className="session-view">
        <div className="session-loading card">
          <Spinner label="Connecting to live session…" />
        </div>
      </div>
    );
  }

  const stats = snapshot.stats;
  const batches = snapshot.batches ?? [];
  const batchCounts = batches.reduce(
    (acc, b) => {
      if (b.status === 'Pending') acc.pending += 1;
      else if (b.status === 'Anchored') acc.anchored += 1;
      else if (b.status === 'Failed') acc.failed += 1;
      return acc;
    },
    { pending: 0, anchored: 0, failed: 0 },
  );
  const total = snapshot.devices.length;
  const revokedCount = snapshot.devices.filter((d) => d.status === 'Revoked').length;
  const compromisedCount = snapshot.devices.filter(
    (d) =>
      d.compromised_at !== null &&
      d.compromised_at !== undefined &&
      d.compromised_at <= snapshot.time,
  ).length;

  const terminal = isTerminalStatus(snapshot.status);
  const canPause = snapshot.status === 'running' && !busyAction;
  const canResume = (snapshot.status === 'paused' || snapshot.paused) && !terminal && !busyAction;
  const canStep = !terminal && !busyAction;
  const progress = snapshot.duration_s > 0 ? clamp(snapshot.time / snapshot.duration_s, 0, 1) : 0;
  const offered = stats.offered ?? 0;
  const accepted = stats.accepted ?? 0;
  const acceptedRatio = offered > 0 ? accepted / offered : 0;
  const capacity = snapshot.gateway.queue_capacity;

  const connectionBadge =
    connection === 'sse'
      ? { cls: 'badge-green', text: '● SSE live' }
      : connection === 'polling'
        ? { cls: 'badge-amber', text: '◌ Polling fallback' }
        : connection === 'connecting'
          ? { cls: 'badge-slate', text: 'Connecting…' }
          : { cls: 'badge-slate', text: 'Stream closed' };

  const deviceOptions = snapshot.devices.map((d) => d.device_id);
  if (recordFilter.device_id && !deviceOptions.includes(recordFilter.device_id)) {
    deviceOptions.unshift(recordFilter.device_id);
  }

  return (
    <div className="session-view" data-testid="session-view">
      <div className="session-header card">
        <div className="session-header-row">
          <div className="session-id-block">
            <div className="session-title-line">
              <span className="session-id" title="Live session id">
                Session <code>{snapshot.session_id}</code>
              </span>
              <Badge className="badge-indigo">{(snapshot.scenario || '').toUpperCase()}</Badge>
              <Badge className={sessionStatusClass(snapshot.status)} testId="session-status">
                {snapshot.status}
              </Badge>
              <Badge className={connectionBadge.cls}>{connectionBadge.text}</Badge>
              {snapshot.strategy && <Badge className="badge-slate">strategy: {snapshot.strategy}</Badge>}
              {snapshot.policy && <Badge className="badge-slate">policy: {snapshot.policy}</Badge>}
              <Badge className="badge-slate">seed {snapshot.seed}</Badge>
            </div>
            <div className="honest-label">
              Simulated ledger (simulation model) — not a deployed Hyperledger Fabric network. The separate{' '}
              <code>fabric/</code> prototype is not connected to this view.
            </div>
          </div>
          <div className="session-time-block">
            <div className="session-time-text">
              <strong>{fmtNum(snapshot.time, 1)} s</strong>
              <span>
                / {fmtNum(snapshot.duration_s, 1)} s simulated · warmup {fmtNum(snapshot.warmup_s, 1)} s
              </span>
            </div>
            <div className="progress-bar" aria-label="Simulation progress">
              <div className="progress-fill" style={{ width: `${(progress * 100).toFixed(2)}%` }} />
            </div>
          </div>
        </div>

        <div className="session-controls">
          <div className="control-group">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!canPause || !!busyAction}
              onClick={handlePause}
              data-testid="btn-pause"
            >
              ⏸ Pause
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!canResume || !!busyAction}
              onClick={handleResume}
              data-testid="btn-resume"
            >
              ▶ Resume
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!canStep}
              onClick={() => handleStep(1)}
              data-testid="btn-step"
            >
              ⏭ Step
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!canStep}
              onClick={() => handleStep(10)}
              data-testid="btn-step10"
            >
              ⏭ Step ×10
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!!busyAction}
              onClick={handleReset}
              data-testid="btn-reset"
            >
              ↺ Reset
            </button>
            <button
              type="button"
              className="btn btn-danger btn-sm"
              disabled={!!busyAction}
              onClick={handleDelete}
              data-testid="btn-delete-session"
            >
              ■ Stop &amp; delete
            </button>
          </div>
          <div className="speed-control">
            <label htmlFor="speed-slider" className="speed-label">
              Speed <strong>{fmtSpeed(LIVE_SPEED_PRESETS[speedIdx])}</strong>
              <span className="muted"> (sim s / real s)</span>
            </label>
            <div className="speed-slider-row">
              <span className="speed-tick">0.5×</span>
              <input
                id="speed-slider"
                type="range"
                min={0}
                max={LIVE_SPEED_PRESETS.length - 1}
                step={1}
                value={speedIdx}
                onChange={(e) => handleSpeedChange(Number(e.target.value))}
                data-testid="speed-slider"
              />
              <span className="speed-tick">500×</span>
            </div>
          </div>
        </div>
        {(actionError || fatalError) && (
          <div className="session-errors">
            {actionError && <ErrorBox onDismiss={() => setActionError(null)}>{actionError}</ErrorBox>}
            {fatalError && <ErrorBox onDismiss={() => setFatalError(null)}>{fatalError}</ErrorBox>}
          </div>
        )}
      </div>

      <div className="kpi-grid" data-testid="kpi-grid">
        <KpiCard label="Offered" value={fmtInt(stats.offered)} sub={`${fmtNum(offered, 0)} generated`} tone="slate" />
        <KpiCard
          label="Accepted"
          value={fmtInt(stats.accepted)}
          sub={`${(acceptedRatio * 100).toFixed(1)}% of offered`}
          tone="green"
        />
        <KpiCard label="Rejected" value={fmtInt(stats.rejected)} sub={`${fmtInt(stats.violations)} violation(s)`} tone="amber" />
        <KpiCard
          label="Dropped"
          value={fmtInt(stats.dropped)}
          sub={`${fmtInt(stats.queue_overflows)} queue overflow(s)`}
          tone="red"
        />
        <KpiCard
          label="Queue len / max"
          value={`${fmtInt(snapshot.queue_len)} / ${fmtInt(snapshot.gateway.queue_max_len)}`}
          sub={`capacity ${capacity ?? '∞'}`}
          tone="blue"
        />
        <KpiCard
          label="Batches"
          value={fmtInt(batches.length)}
          sub={`${batchCounts.anchored} anchored · ${batchCounts.pending} pending · ${batchCounts.failed} failed`}
          tone="blue"
        />
        <KpiCard
          label="Anchored records"
          value={fmtInt(stats.anchored_records)}
          sub={`${fmtInt(stats.anchored_batches)} anchored batch(es)`}
          tone="purple"
        />
        <KpiCard
          label="Detections"
          value={fmtInt(stats.detections)}
          sub={`${fmtInt(stats.tampered_records)} tampered record(s)`}
          tone="purple"
        />
        <KpiCard
          label="Revoked devices"
          value={fmtInt(stats.revoked_devices)}
          sub={`${compromisedCount} compromised of ${total} · ${revokedCount} revoked`}
          tone="red"
        />
        <KpiCard label="Pending records" value={fmtInt(stats.pending_records)} sub="awaiting policy decision" tone="amber" />
        <KpiCard
          label="Records tracked"
          value={fmtInt(snapshot.record_count)}
          sub={`${fmtInt(snapshot.event_count)} backend events`}
          tone="slate"
        />
      </div>

      <Card
        title="Live architecture"
        subtitle="Driven only by backend snapshot/events · flows animate on recent activity · click devices or batches to inspect"
        className="diagram-card"
        actions={
          <div className="diagram-legend">
            <span className="legend-item">
              <span className="legend-line legend-line-flow" /> active flow
            </span>
            <span className="legend-item">
              <span className="legend-line legend-line-danger" /> tamper / detection
            </span>
            <span className="legend-item">
              <span className="legend-line legend-line-idle" /> idle link
            </span>
          </div>
        }
      >
        <ArchitectureDiagram
          snapshot={snapshot}
          events={events}
          activityRef={activityRef}
          inspector={inspector}
          onInspect={handleInspect}
        />
      </Card>

      <LiveCharts timeseries={timeseries} snapshot={snapshot} />

      <EventFeed events={events} />

      <Card
        title="Records"
        subtitle={`Latest ${fmtInt(recordsData.records.length)} of ${fmtInt(recordsData.total)} record(s) matching the filter · newest first${
          recordsData.loading ? ' · refreshing…' : ''
        }`}
        actions={
          <div className="table-filters">
            <label className="inline-field">
              <span>Device</span>
              <select
                value={recordFilter.device_id}
                onChange={(e) => updateRecordFilter({ device_id: e.target.value })}
                data-testid="records-device-filter"
              >
                <option value="">All devices</option>
                {deviceOptions.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </label>
            <label className="inline-field">
              <span>Status</span>
              <select
                value={recordFilter.status}
                onChange={(e) => updateRecordFilter({ status: e.target.value })}
                data-testid="records-status-filter"
              >
                <option value="">All statuses</option>
                {RECORD_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          </div>
        }
        bodyClassName="table-card-body"
      >
        {recordsDesc.length === 0 ? (
          <EmptyState>
            {recordsData.total === 0 && offered === 0
              ? 'No records have been generated yet (0 records).'
              : 'No records match the current filter.'}
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table className="data-table" data-testid="records-table">
              <thead>
                <tr>
                  <th>Device</th>
                  <th>#</th>
                  <th>Leaf</th>
                  <th>Status</th>
                  <th>Reason</th>
                  <th>Batch</th>
                  <th>Flags</th>
                  <th>Created (s)</th>
                </tr>
              </thead>
              <tbody>
                {recordsDesc.map((r) => (
                  <tr
                    key={r.leaf}
                    className="clickable"
                    onClick={() => setInspector({ kind: 'record', record: r })}
                  >
                    <td>{r.device_id}</td>
                    <td>{r.counter}</td>
                    <td className="mono">{r.leaf_short || shortHash(r.leaf, 10)}</td>
                    <td>
                      <Badge className={recordStatusClass(r.status)}>{r.status}</Badge>
                    </td>
                    <td title={r.reason}>{truncate(r.reason || '—', 24)}</td>
                    <td>{r.batch_seq !== null && r.batch_seq !== undefined ? `#${r.batch_seq}` : '—'}</td>
                    <td>
                      {r.malicious && <Badge className="badge-red">malicious</Badge>}{' '}
                      {r.violation && <Badge className="badge-amber">violation</Badge>}{' '}
                      {r.source_revoked && <Badge className="badge-orange">src revoked</Badge>}
                    </td>
                    <td>{fmtNum(r.created_at, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card
        title="Batches"
        subtitle={`Latest ${fmtInt(batchesDesc.length)} of ${fmtInt(batches.length)} batch(es) · newest first · click a row to inspect root, proofs and leaves`}
        bodyClassName="table-card-body"
      >
        {batchesDesc.length === 0 ? (
          <EmptyState>No batch sealed yet (0 batches). Batches appear when the gateway seals a batch.</EmptyState>
        ) : (
          <div className="table-scroll">
            <table className="data-table" data-testid="batches-table">
              <thead>
                <tr>
                  <th>Seq</th>
                  <th>Status</th>
                  <th>Size</th>
                  <th>Root</th>
                  <th>Attempts</th>
                  <th>Sealed (s)</th>
                  <th>Commit sched. (s)</th>
                  <th>Flags</th>
                  <th>Detected (s)</th>
                </tr>
              </thead>
              <tbody>
                {batchesDesc.map((b) => (
                  <tr
                    key={b.seq}
                    className="clickable"
                    onClick={() => setInspector({ kind: 'batch', batch: b })}
                  >
                    <td>#{b.seq}</td>
                    <td>
                      <Badge className={batchStatusClass(b.status)}>{b.status}</Badge>
                    </td>
                    <td>{b.size}</td>
                    <td className="mono" title={b.root}>
                      {shortHash(b.root_short || b.root, 16)}
                    </td>
                    <td>
                      {b.attempts}
                      {b.failed_attempts ? ` (fail ${b.failed_attempts})` : ''}
                    </td>
                    <td>{fmtNum(b.sealed_at, 2)}</td>
                    <td>{b.committed_at !== null && b.committed_at !== undefined ? fmtNum(b.committed_at, 2) : '—'}</td>
                    <td>{b.flagged_sources?.length ? b.flagged_sources.length : '—'}</td>
                    <td>{b.detected_at !== null && b.detected_at !== undefined ? fmtNum(b.detected_at, 2) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {inspector && (
        <Inspector
          sessionId={sessionId}
          target={inspector}
          version={refreshCount}
          snapshot={snapshot}
          onClose={() => setInspector(null)}
          onInspect={handleInspect}
        />
      )}
    </div>
  );
}
