import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { LiveEvent } from '../types';
import { EventFeed } from './EventFeed';

function ev(index: number, type: string, data: Record<string, unknown> = {}): LiveEvent {
  return { index, time: index * 0.1, type, data };
}

describe('EventFeed', () => {
  it('shows an empty state when there are no events', () => {
    render(<EventFeed events={[]} />);
    expect(screen.getByText(/No events received yet/)).toBeInTheDocument();
  });

  it('lists events newest-first', () => {
    render(
      <EventFeed
        events={[
          ev(0, 'record_generated', { record: 'aaa', device_id: 'd0' }),
          ev(1, 'batch_sealed', { batch_seq: 1, size: 2 }),
        ]}
      />,
    );
    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent('batch_sealed');
    expect(items[1]).toHaveTextContent('record_generated');
  });

  it('filters events by type through the select', () => {
    render(
      <EventFeed
        events={[
          ev(0, 'record_generated', { record: 'aaa' }),
          ev(1, 'record_rejected', { record: 'bbb', reason: 'replay' }),
          ev(2, 'record_generated', { record: 'ccc' }),
        ]}
      />,
    );
    fireEvent.change(screen.getByTestId('event-type-filter'), { target: { value: 'record_rejected' } });
    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(1);
    expect(items[0]).toHaveTextContent('record_rejected');
    expect(items[0]).toHaveTextContent('replay');
  });

  it('describes events with human-readable text', () => {
    render(<EventFeed events={[ev(0, 'device_revoked', { device_id: 'd7', reason: 'low reputation' })]} />);
    expect(screen.getByText('d7 · revoked · low reputation')).toBeInTheDocument();
  });
});
