import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { FilterOptions } from '../types';
import { FilterControls } from './FilterControls';

const OPTIONS: FilterOptions = {
  subscenarios: ['s2a', 's2b'],
  strategies: ['manual', 'periodic', 'reputation'],
  seeds: [0, 1],
};

describe('FilterControls', () => {
  it('renders one select per non-empty filter category', () => {
    render(<FilterControls options={OPTIONS} value={{}} onChange={vi.fn()} />);
    expect(screen.getByTestId('filter-subscenario')).toBeInTheDocument();
    expect(screen.getByTestId('filter-strategy')).toBeInTheDocument();
    expect(screen.getByTestId('filter-seed')).toBeInTheDocument();
    // No attack_types/policies/etc. in OPTIONS → those selects must not render.
    expect(screen.queryByTestId('filter-attack_type')).toBeNull();
  });

  it('shows a hint when there are no filter options', () => {
    render(<FilterControls options={{}} value={{}} onChange={vi.fn()} />);
    expect(screen.getByText(/No filter options reported/)).toBeInTheDocument();
  });

  it('sets and clears filter values through onChange', () => {
    const onChange = vi.fn();
    render(<FilterControls options={OPTIONS} value={{ strategy: 'manual' }} onChange={onChange} />);

    const strategy = screen.getByTestId('filter-strategy') as HTMLSelectElement;
    expect(strategy.value).toBe('manual');

    fireEvent.change(strategy, { target: { value: 'reputation' } });
    expect(onChange).toHaveBeenLastCalledWith({ strategy: 'reputation' });

    fireEvent.change(strategy, { target: { value: '' } });
    // Clearing removes the key, so the final callback carries no strategy.
    expect(onChange).toHaveBeenLastCalledWith({});
  });

  it('reflects an external value on the seed select', () => {
    render(<FilterControls options={OPTIONS} value={{ seed: '1' }} onChange={vi.fn()} />);
    expect((screen.getByTestId('filter-seed') as HTMLSelectElement).value).toBe('1');
  });
});
