import { useEffect, useRef, useState } from 'react';
import { JsonConfigEditor } from '../components/JsonEditor';
import { Spinner, ValidationErrors } from '../components/Common';
import type { ScenarioConfig, ScenarioId, ValidationIssue } from '../types';
import { setPath } from '../utils';

export interface ConfigCheck {
  state: 'idle' | 'valid' | 'invalid' | 'error';
  issues: ValidationIssue[];
  message: string;
}

interface Props {
  scenario: ScenarioId;
  config: ScenarioConfig | null;
  loading: boolean;
  error: string | null;
  busy: boolean;
  check: ConfigCheck;
  onScenarioChange: (scenario: ScenarioId) => void;
  onConfigChange: (next: ScenarioConfig) => void;
  /** Validate a config; when valid the parent normalises + replaces the current config. */
  onValidate: (cfg: ScenarioConfig) => void;
  onStart: () => void;
  onResetDefaults: () => void;
}

const SCENARIOS: { id: ScenarioId; title: string; sub: string }[] = [
  { id: 's1', title: 'S1 · Statistical anchoring', sub: 'Batching, queueing, ledger, tamper & audit' },
  { id: 's2', title: 'S2 · Revocation', sub: 'Manual / periodic / reputation strategies' },
  { id: 's3', title: 'S3 · Combined policies', sub: 'Pending-record policies under attack' },
];

const LEDGER_PROFILES = ['fast', 'normal', 'slow', 'congested'];
const AUDIT_STRATEGIES = [
  'hybrid',
  'verify_after_commit',
  'periodic_full',
  'random_sampling',
  'on_demand',
];
const TAMPER_SCENARIOS = ['pre_anchoring', 'historical', 'multiple', 'selective', 'repeated'];
const S2_STRATEGIES = ['manual', 'periodic', 'reputation'];
const S2_METHODS = ['ewma', 'sliding_window'];
const S3_POLICIES = ['anchor_all', 'reject_pending', 'anchor_mark_revoked'];

// ------------------------------------------------------------ field widgets --
interface NumFieldProps {
  label: string;
  value: number | undefined | null;
  onChange: (v: number | undefined) => void;
  min?: number;
  max?: number;
  step?: number;
  hint?: string;
  placeholder?: string;
  disabled?: boolean;
  testId?: string;
}

function NumField({ label, value, onChange, min, max, step, hint, placeholder, disabled, testId }: NumFieldProps) {
  const [text, setText] = useState(value === undefined || value === null ? '' : String(value));
  const focused = useRef(false);

  useEffect(() => {
    if (!focused.current) setText(value === undefined || value === null ? '' : String(value));
  }, [value]);

  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <input
        type="number"
        className="input"
        value={text}
        min={min}
        max={max}
        step={step ?? 'any'}
        placeholder={placeholder}
        disabled={disabled}
        data-testid={testId}
        onFocus={() => {
          focused.current = true;
        }}
        onBlur={() => {
          focused.current = false;
          setText(value === undefined || value === null ? '' : String(value));
        }}
        onChange={(e) => {
          const raw = e.target.value;
          setText(raw);
          if (raw.trim() === '') {
            onChange(undefined);
            return;
          }
          const n = Number(raw);
          if (Number.isFinite(n)) onChange(n);
        }}
      />
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

interface SelectFieldProps {
  label: string;
  value: string;
  options: { value: string; label?: string }[] | string[];
  onChange: (v: string) => void;
  hint?: string;
  disabled?: boolean;
  testId?: string;
}

function SelectField({ label, value, options, onChange, hint, disabled, testId }: SelectFieldProps) {
  const opts = options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o));
  const hasCurrent = opts.some((o) => o.value === value);
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <select
        className="select"
        value={hasCurrent ? value : ''}
        disabled={disabled}
        data-testid={testId}
        onChange={(e) => onChange(e.target.value)}
      >
        {!hasCurrent && <option value="">{value || '—'}</option>}
        {opts.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label ?? o.value}
          </option>
        ))}
      </select>
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

function num(v: any): number | undefined {
  if (v === null || v === undefined || v === '') return undefined;
  const n = Number(v);
  return Number.isFinite(n) ? n : undefined;
}

// ------------------------------------------------------------------ form ----
export function LiveConfigForm({
  scenario,
  config,
  loading,
  error,
  busy,
  check,
  onScenarioChange,
  onConfigChange,
  onValidate,
  onStart,
  onResetDefaults,
}: Props) {
  const [jsonOpen, setJsonOpen] = useState(false);

  useEffect(() => {
    setJsonOpen(false);
  }, [scenario]);

  if (error) {
    return (
      <div className="config-panel">
        <ScenarioTabs scenario={scenario} onScenarioChange={onScenarioChange} disabled={busy} />
        <div className="inline-error">Could not load defaults: {error}</div>
      </div>
    );
  }

  if (loading || !config) {
    return (
      <div className="config-panel">
        <ScenarioTabs scenario={scenario} onScenarioChange={onScenarioChange} disabled={busy} />
        <div className="empty-state">
          <Spinner label="Loading default configuration…" />
        </div>
      </div>
    );
  }

  const set = (path: string, value: any) => onConfigChange(setPath(config, path, value));

  const onLambda = (v: number | undefined) => {
    let next = setPath(config, 'lambda_global', v);
    if (Array.isArray(config.lambda_levels)) {
      next = setPath(next, 'lambda_levels', v === undefined ? [] : [v]);
    }
    onConfigChange(next);
  };

  const onLedgerProfile = (profile: string) => {
    let next = setPath(config, 'ledger.profile', profile);
    // The backend uses explicit median/sigma/failure_rate overrides when present,
    // which would mask the chosen profile: clear them so the profile drives the model.
    next = setPath(next, 'ledger.median_s', undefined);
    next = setPath(next, 'ledger.sigma', undefined);
    if (scenario !== 's3') next = setPath(next, 'ledger.failure_rate', undefined);
    onConfigChange(next);
  };

  // ---- S1 derived values
  const s1BatchSize = num(config.batch_size) ?? num(config.batch_sizes?.[0]) ?? 10;
  const s1Interval = num(config.interval_s) ?? num(config.intervals_s?.[0]) ?? 5;

  // ---- S2 derived values
  const subscenarios: Record<string, any> =
    config.subscenarios && typeof config.subscenarios === 'object' ? config.subscenarios : {};
  const subKeys = Object.keys(subscenarios);
  const s2Sub = typeof config.subscenario === 'string' && subKeys.includes(config.subscenario)
    ? config.subscenario
    : subKeys[0] ?? '';
  const s2Strategy = String(config.strategy ?? 'reputation');
  const rep = config.reputation ?? {};
  const s2Method = String(config.method ?? rep.method ?? rep.methods?.[0] ?? 'ewma');
  const s2Alpha = num(config.alpha) ?? num(rep.alpha) ?? num(rep.alphas?.[0]) ?? 0.9;
  const s2Tau = num(config.tau) ?? num(rep.tau) ?? num(rep.taus?.[0]) ?? 0.7;
  const s2Periodic = num(config.periodic_interval_s) ?? num(config.periodic_s?.[0]) ?? 60;
  const manualProfiles: Record<string, any> =
    config.manual?.profiles && typeof config.manual.profiles === 'object' ? config.manual.profiles : {};
  const manualProfileOptions = Array.from(new Set(['normal', 'delayed', 'missed', ...Object.keys(manualProfiles)]));
  const s2ManualProfile = String(config.manual_profile ?? 'normal');
  const manualProfileInfo = manualProfiles[s2ManualProfile];

  // ---- S3 derived values
  const s3Policy = String(config.policy ?? config.policies?.[0] ?? 'anchor_all');

  const startDisabled = busy || check.state === 'invalid' || loading;

  return (
    <div className="config-panel" data-testid="live-config-form">
      <ScenarioTabs scenario={scenario} onScenarioChange={onScenarioChange} disabled={busy} />

      <div className="config-scroll">
        <div className="form-section">
          <div className="form-section-title">Common parameters</div>
          <div className="form-grid">
            <NumField
              label="Duration (s)"
              value={num(config.duration_s)}
              min={1}
              step={10}
              testId="cfg-duration"
              onChange={(v) => set('duration_s', v)}
            />
            <NumField
              label="Warmup (s)"
              value={num(config.warmup_s) ?? 0}
              min={0}
              step={5}
              onChange={(v) => set('warmup_s', v)}
            />
            <NumField
              label="Devices"
              value={num(config.num_devices)}
              min={1}
              step={1}
              onChange={(v) => set('num_devices', v)}
            />
            <NumField
              label="Offered load λ (rec/s)"
              value={num(config.lambda_global)}
              min={0.1}
              step={10}
              testId="cfg-lambda"
              onChange={onLambda}
            />
            <NumField
              label="Seed (optional)"
              value={num(config.seed)}
              min={0}
              step={1}
              placeholder="first seed / 0"
              hint="Backend defaults to seeds[0] when empty"
              onChange={(v) => set('seed', v === undefined ? undefined : Math.trunc(v))}
            />
          </div>
        </div>

        {scenario === 's1' && (
          <>
            <div className="form-section">
              <div className="form-section-title">Gateway &amp; batching</div>
              <div className="form-grid">
                <NumField
                  label="Batch size (records)"
                  value={s1BatchSize}
                  min={1}
                  step={1}
                  testId="cfg-batch-size"
                  onChange={(v) => {
                    let next = setPath(config, 'batch_size', v);
                    next = setPath(next, 'batch_sizes', v === undefined ? undefined : [v]);
                    onConfigChange(next);
                  }}
                />
                <NumField
                  label="Batch interval (s)"
                  value={s1Interval}
                  min={0.1}
                  step={1}
                  testId="cfg-interval"
                  onChange={(v) => {
                    let next = setPath(config, 'interval_s', v);
                    next = setPath(next, 'intervals_s', v === undefined ? undefined : [v]);
                    onConfigChange(next);
                  }}
                />
                <NumField
                  label="Gateway service rate (rec/s)"
                  value={num(config.gateway?.service_rate_rec_s)}
                  min={1}
                  step={10}
                  onChange={(v) => set('gateway.service_rate_rec_s', v)}
                />
                <NumField
                  label="Queue capacity (records)"
                  value={num(config.gateway?.queue_capacity)}
                  min={1}
                  step={50}
                  onChange={(v) => set('gateway.queue_capacity', v === undefined ? undefined : Math.trunc(v))}
                />
              </div>
            </div>
            <div className="form-section">
              <div className="form-section-title">Simulated ledger, audit &amp; tamper</div>
              <div className="form-grid">
                <SelectField
                  label="Ledger profile"
                  value={String(config.ledger?.profile ?? 'normal')}
                  options={LEDGER_PROFILES}
                  onChange={onLedgerProfile}
                  hint="Changes clear explicit median/sigma overrides"
                  testId="cfg-ledger-profile"
                />
                <SelectField
                  label="Audit strategy"
                  value={String(config.audit?.strategy ?? 'hybrid')}
                  options={AUDIT_STRATEGIES}
                  onChange={(v) => set('audit.strategy', v)}
                />
                <SelectField
                  label="Tamper scenario"
                  value={String(config.tamper?.scenario ?? 'pre_anchoring')}
                  options={TAMPER_SCENARIOS}
                  onChange={(v) => set('tamper.scenario', v)}
                />
              </div>
            </div>
          </>
        )}

        {scenario === 's2' && (
          <>
            <div className="form-section">
              <div className="form-section-title">Attack profile (subscenario)</div>
              <div className="form-grid">
                <SelectField
                  label="Subscenario"
                  value={s2Sub}
                  options={subKeys.length ? subKeys : ['s2a']}
                  onChange={(v) => set('subscenario', v)}
                  testId="cfg-subscenario"
                />
                <SelectField
                  label="Revocation strategy"
                  value={s2Strategy}
                  options={S2_STRATEGIES}
                  onChange={(v) => set('strategy', v)}
                  testId="cfg-strategy"
                />
              </div>
              {s2Sub && subscenarios[s2Sub] && (
                <div className="field-hint profile-json" title={JSON.stringify(subscenarios[s2Sub])}>
                  {Object.entries(subscenarios[s2Sub])
                    .map(([k, v]) =>
                      `${k}=${typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v)}`,
                    )
                    .join(' · ')}
                </div>
              )}
            </div>

            <div className="form-section">
              <div className="form-section-title">Strategy parameters</div>
              <div className="form-grid">
                {s2Strategy === 'reputation' && (
                  <>
                    <SelectField
                      label="Method"
                      value={s2Method}
                      options={S2_METHODS}
                      onChange={(v) => set('method', v)}
                      testId="cfg-method"
                    />
                    <NumField
                      label="Alpha (EWMA smoothing)"
                      value={s2Alpha}
                      min={0.01}
                      max={0.99}
                      step={0.01}
                      onChange={(v) => set('alpha', v)}
                    />
                    <NumField
                      label="Tau (revocation threshold)"
                      value={s2Tau}
                      min={0.01}
                      max={0.99}
                      step={0.01}
                      onChange={(v) => set('tau', v)}
                    />
                  </>
                )}
                {s2Strategy === 'periodic' && (
                  <NumField
                    label="Periodic interval (s)"
                    value={s2Periodic}
                    min={0.1}
                    step={10}
                    onChange={(v) => {
                      let next = setPath(config, 'periodic_interval_s', v);
                      if (Array.isArray(config.periodic_s) && v !== undefined) {
                        next = setPath(next, 'periodic_s', [v]);
                      }
                      onConfigChange(next);
                    }}
                  />
                )}
                {s2Strategy === 'manual' && (
                  <SelectField
                    label="Manual profile"
                    value={s2ManualProfile}
                    options={manualProfileOptions}
                    onChange={(v) => set('manual_profile', v)}
                    hint={
                      manualProfileInfo
                        ? `mean_delay_s=${manualProfileInfo.mean_delay_s ?? '—'}, sigma=${
                            manualProfileInfo.sigma ?? '—'
                          }, miss_prob=${manualProfileInfo.miss_prob ?? 0}`
                        : 'Profile parameters come from manual.profiles'
                    }
                    testId="cfg-manual-profile"
                  />
                )}
                {(s2Strategy === 'manual' || s2Strategy === 'periodic') && (
                  <NumField
                    label="Alert threshold (severity sum)"
                    value={num(config.fairness?.alert_threshold)}
                    min={0.1}
                    step={0.5}
                    hint="Fairness: shared observed-violation signal"
                    onChange={(v) => set('fairness.alert_threshold', v)}
                  />
                )}
              </div>
            </div>
          </>
        )}

        {scenario === 's3' && (
          <>
            <div className="form-section">
              <div className="form-section-title">Revocation policy &amp; attack</div>
              <div className="form-grid">
                <SelectField
                  label="Pending-record policy"
                  value={s3Policy}
                  options={S3_POLICIES}
                  onChange={(v) => set('policy', v)}
                  testId="cfg-policy"
                />
                <NumField
                  label="Compromised fraction"
                  value={num(config.attack?.compromise_fraction)}
                  min={0}
                  max={1}
                  step={0.01}
                  onChange={(v) => set('attack.compromise_fraction', v)}
                />
                <NumField
                  label="Violation probability"
                  value={num(config.attack?.violation_prob)}
                  min={0}
                  max={1}
                  step={0.05}
                  onChange={(v) => set('attack.violation_prob', v)}
                />
              </div>
            </div>
            <div className="form-section">
              <div className="form-section-title">Simulated ledger</div>
              <div className="form-grid">
                <SelectField
                  label="Ledger profile"
                  value={String(config.ledger?.profile ?? 'normal')}
                  options={LEDGER_PROFILES}
                  onChange={onLedgerProfile}
                  hint="Changes clear explicit median/sigma overrides"
                  testId="cfg-ledger-profile"
                />
                <NumField
                  label="Failure rate (0–1)"
                  value={num(config.ledger?.failure_rate)}
                  min={0}
                  max={1}
                  step={0.01}
                  placeholder="profile default"
                  hint="Empty = use profile's failure rate"
                  onChange={(v) => set('ledger.failure_rate', v)}
                />
              </div>
            </div>
          </>
        )}

        <div className="form-section">
          <details
            className="json-details"
            open={jsonOpen}
            onToggle={(e) => setJsonOpen((e.currentTarget as HTMLDetailsElement).open)}
          >
            <summary>Show full JSON config (advanced editing)</summary>
            {jsonOpen && (
              <JsonConfigEditor
                config={config}
                rows={16}
                disabled={busy}
                applyLabel="Apply & validate JSON"
                onApply={onValidate}
                onValidate={onValidate}
                issues={check.issues}
                statusText={check.state === 'valid' ? check.message : null}
                statusTone="ok"
                applyTestId="live-json-apply"
              />
            )}
          </details>
        </div>

        {check.state === 'invalid' && !jsonOpen && <ValidationErrors issues={check.issues} />}
        {check.state === 'error' && !jsonOpen && <div className="inline-error">{check.message}</div>}
      </div>

      <div className="config-footer">
        <button
          type="button"
          className="btn btn-primary btn-block"
          disabled={startDisabled}
          onClick={onStart}
          data-testid="start-live-btn"
        >
          {busy ? 'Starting…' : '▶ Start live session'}
        </button>
        <div className="config-footer-row">
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => onValidate(config)}>
            Validate config
          </button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onResetDefaults}>
            Reset defaults
          </button>
        </div>
        {check.state === 'valid' && !jsonOpen && <div className="inline-status inline-ok">{check.message}</div>}
        <div className="config-note">
          The backend validates the config (<code>/api/configs/validate</code>) before every start. Starting
          launches a SimPy simulation thread on the server; this page only visualises its state.
        </div>
      </div>
    </div>
  );
}

function ScenarioTabs({
  scenario,
  onScenarioChange,
  disabled,
}: {
  scenario: ScenarioId;
  onScenarioChange: (s: ScenarioId) => void;
  disabled?: boolean;
}) {
  return (
    <div className="scenario-tabs" role="tablist" aria-label="Scenario">
      {SCENARIOS.map((s) => (
        <button
          key={s.id}
          type="button"
          role="tab"
          aria-selected={scenario === s.id}
          className={`scenario-tab${scenario === s.id ? ' active' : ''}`}
          disabled={disabled}
          onClick={() => onScenarioChange(s.id)}
          data-testid={`scenario-${s.id}`}
        >
          <span className="scenario-tab-title">{s.title}</span>
          <span className="scenario-tab-sub">{s.sub}</span>
        </button>
      ))}
    </div>
  );
}
