import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { About } from './About';

describe('About page', () => {
  it('renders the scenario cards for S1, S2 and S3', () => {
    render(<About />);
    expect(screen.getByText(/S1 — Statistical anchoring/)).toBeInTheDocument();
    expect(screen.getByText(/S2 — Revocation strategies/)).toBeInTheDocument();
    expect(screen.getByText(/S3 — Combined policies/)).toBeInTheDocument();
  });

  it('carries the simulated-ledger honesty label', () => {
    render(<About />);
    const warn = screen.getByText(/Simulated ledger/i);
    expect(warn).toBeInTheDocument();
    expect(screen.getByText(/deployed Hyperledger Fabric network/i)).toBeInTheDocument();
  });

  it('documents the implemented vs simulated layers', () => {
    render(<About />);
    expect(screen.getByText('Cryptography & data structures')).toBeInTheDocument();
    expect(screen.getAllByText(/Gateway/).length).toBeGreaterThan(0);
    expect(screen.getByText('Ledger / anchoring')).toBeInTheDocument();
  });

  it('points to the separate Fabric prototype without merging its results', () => {
    render(<About />);
    expect(screen.getByText(/independent of this dashboard/i)).toBeInTheDocument();
  });
});
