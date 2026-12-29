import { useEffect, useState } from 'react';
import { ValidationErrors } from './Common';
import { parseJsonText } from '../utils';
import type { ScenarioConfig, ValidationIssue } from '../types';

interface JsonConfigEditorProps {
  /** Current backend-validated config, serialised into the textarea when it changes. */
  config: ScenarioConfig | null;
  /** Optional externally supplied text (e.g. loaded from defaults). */
  resetToken?: number;
  rows?: number;
  disabled?: boolean;
  applyLabel?: string;
  validateLabel?: string;
  onApply: (config: ScenarioConfig) => void;
  onValidate?: (config: ScenarioConfig) => void;
  /** Controlled error list (e.g. from a failed validation). */
  issues?: ValidationIssue[];
  /** Controlled success/error message from the parent. */
  statusText?: string | null;
  statusTone?: 'ok' | 'error' | 'muted';
  applyTestId?: string;
}

/**
 * JSON textarea for scenario configs. The text is kept as a draft until the
 * user applies/validates it; parse errors are shown inline before any request.
 */
export function JsonConfigEditor({
  config,
  resetToken = 0,
  rows = 18,
  disabled = false,
  applyLabel = 'Apply & validate',
  validateLabel = 'Validate',
  onApply,
  onValidate,
  issues = [],
  statusText,
  statusTone = 'muted',
  applyTestId,
}: JsonConfigEditorProps) {
  const [text, setText] = useState(() => JSON.stringify(config ?? {}, null, 2));
  const [dirty, setDirty] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);

  // Re-sync the draft whenever the authoritative config or scenario changes,
  // unless the user has unapplied edits in the textarea.
  useEffect(() => {
    if (!dirty) setText(JSON.stringify(config ?? {}, null, 2));
  }, [config, resetToken, dirty]);

  const parse = (): ScenarioConfig | null => {
    const res = parseJsonText(text);
    if (!res.ok) {
      setParseError(res.error);
      return null;
    }
    if (res.value === null || typeof res.value !== 'object' || Array.isArray(res.value)) {
      setParseError('Config must be a JSON object');
      return null;
    }
    setParseError(null);
    return res.value as ScenarioConfig;
  };

  return (
    <div className="json-editor">
      <textarea
        className="json-textarea"
        spellCheck={false}
        rows={rows}
        value={text}
        disabled={disabled}
        onChange={(e) => {
          setText(e.target.value);
          setDirty(true);
          setParseError(null);
        }}
        data-testid={applyTestId ? `${applyTestId}-textarea` : undefined}
        aria-label="JSON configuration"
      />
      {parseError && <div className="inline-error">JSON parse error: {parseError}</div>}
      <div className="json-editor-actions">
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={disabled}
          onClick={() => {
            const cfg = parse();
            if (cfg) {
              onApply(cfg);
              setDirty(false);
            }
          }}
          data-testid={applyTestId}
        >
          {applyLabel}
        </button>
        {onValidate && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={disabled}
            onClick={() => {
              const cfg = parse();
              if (cfg) onValidate(cfg);
            }}
          >
            {validateLabel}
          </button>
        )}
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          disabled={disabled || !dirty}
          onClick={() => {
            setText(JSON.stringify(config ?? {}, null, 2));
            setDirty(false);
            setParseError(null);
          }}
        >
          Discard edits
        </button>
      </div>
      {parseError ? null : issues.length > 0 ? (
        <ValidationErrors issues={issues} />
      ) : statusText ? (
        <div className={`inline-status inline-${statusTone}`}>{statusText}</div>
      ) : null}
    </div>
  );
}
