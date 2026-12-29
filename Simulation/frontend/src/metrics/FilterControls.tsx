import type { ExperimentFilters, FilterOptions } from '../types';
import { FILTER_CATEGORIES, optionsForCategory } from './filters';

interface Props {
  options: FilterOptions | null | undefined;
  value: ExperimentFilters;
  onChange: (next: ExperimentFilters) => void;
  disabled?: boolean;
  compact?: boolean;
  /** Prefix for data-testid attributes. */
  idPrefix?: string;
}

/** Renders one select per non-empty filter category returned by /filters. */
export function FilterControls({ options, value, onChange, disabled, compact, idPrefix = 'filter' }: Props) {
  const categories = FILTER_CATEGORIES.map((cat) => ({ cat, opts: optionsForCategory(options, cat) })).filter(
    ({ opts }) => opts.length > 0,
  );
  if (!categories.length) {
    return <div className="muted small">No filter options reported for this experiment.</div>;
  }
  return (
    <div className={`filter-grid${compact ? ' filter-grid-compact' : ''}`}>
      {categories.map(({ cat, opts }) => (
        <label className="field" key={cat.key}>
          <span className="field-label">{cat.label}</span>
          <select
            className="select"
            value={value[cat.key] ?? ''}
            disabled={disabled}
            onChange={(e) => {
              const v = e.target.value;
              const next: ExperimentFilters = { ...value };
              if (v === '') delete next[cat.key];
              else next[cat.key] = v;
              onChange(next);
            }}
            data-testid={`${idPrefix}-${cat.key}`}
          >
            <option value="">All</option>
            {opts.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </label>
      ))}
    </div>
  );
}
