import { useMemo, useState } from 'react';
import { Card, EmptyState } from '../components/Common';
import type { LiveEvent } from '../types';
import { describeEvent, eventClass, fmtNum } from '../utils';

interface Props {
  events: LiveEvent[];
  maxItems?: number;
}

/** Live event log: newest first, filterable by backend event type. */
export function EventFeed({ events, maxItems = 150 }: Props) {
  const [typeFilter, setTypeFilter] = useState<string>('all');

  const types = useMemo(() => {
    const set = new Set<string>();
    for (const e of events) set.add(e.type);
    return Array.from(set).sort();
  }, [events]);

  const filtered = useMemo(() => {
    const list = typeFilter === 'all' ? events : events.filter((e) => e.type === typeFilter);
    return list.slice(-maxItems).reverse();
  }, [events, typeFilter, maxItems]);

  return (
    <Card
      title="Event feed"
      subtitle={`Newest first · showing ${filtered.length} of ${events.length} buffered event(s)`}
      className="event-feed-card"
      actions={
        <label className="inline-field">
          <span>Filter</span>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            data-testid="event-type-filter"
          >
            <option value="all">All event types</option>
            {types.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
      }
    >
      {filtered.length === 0 ? (
        <EmptyState>
          {events.length === 0
            ? 'No events received yet. Start a live session to stream simulation events.'
            : `No "${typeFilter}" events in the current buffer.`}
        </EmptyState>
      ) : (
        <ul className="event-list" data-testid="event-list">
          {filtered.map((ev) => (
            <li key={ev.index} className="event-row" title={JSON.stringify(ev.data)}>
              <span className="event-time">{fmtNum(ev.time, 2)}s</span>
              <span className={`badge event-badge ${eventClass(ev.type)}`}>{ev.type}</span>
              <span className="event-desc">{describeEvent(ev)}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
