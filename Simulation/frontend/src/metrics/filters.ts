import type { ExperimentFilters, ExperimentFilterKey, FilterOptions } from '../types';

export interface FilterCategory {
  key: ExperimentFilterKey;
  optionKey: keyof FilterOptions;
  label: string;
}

/** Order in which filter selects are displayed (only non-empty option lists are shown). */
export const FILTER_CATEGORIES: FilterCategory[] = [
  { key: 'subscenario', optionKey: 'subscenarios', label: 'Subscenario' },
  { key: 'attack_type', optionKey: 'attack_types', label: 'Attack type' },
  { key: 'strategy', optionKey: 'strategies', label: 'Strategy' },
  { key: 'method', optionKey: 'methods', label: 'Method' },
  { key: 'policy', optionKey: 'policies', label: 'Policy' },
  { key: 'tamper_scenario', optionKey: 'tamper_scenarios', label: 'Tamper scenario' },
  { key: 'audit_strategy', optionKey: 'audit_strategies', label: 'Audit strategy' },
  { key: 'seed', optionKey: 'seeds', label: 'Seed' },
];

export function optionsForCategory(options: FilterOptions | null | undefined, cat: FilterCategory): string[] {
  if (!options) return [];
  const raw = options[cat.optionKey] as unknown;
  if (!Array.isArray(raw)) return [];
  return raw.filter((v) => v !== null && v !== undefined && v !== '').map((v) => String(v));
}

export function activeFilterCount(filters: ExperimentFilters): number {
  return Object.values(filters).filter((v) => v !== undefined && v !== null && v !== '').length;
}

export function filterSummary(filters: ExperimentFilters): string {
  const parts = Object.entries(filters)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k}=${v}`);
  return parts.length ? parts.join(', ') : 'no filters (all rows)';
}
