import { describe, expect, it } from 'vitest';
import {
  batchStatusClass,
  clamp,
  columnLabel,
  describeEvent,
  eventClass,
  fmtInt,
  fmtMeanStd,
  fmtNum,
  fmtPct,
  fmtSec,
  fmtSpeed,
  getPath,
  isTerminalStatus,
  metricLabel,
  nearestSpeedIndex,
  parseJsonText,
  recordStatusClass,
  runStatusClass,
  sessionStatusClass,
  setPath,
  shortHash,
  truncate,
} from './utils';

describe('fmtNum / fmtInt / fmtSec / fmtPct', () => {
  it('renders em-dash for missing values', () => {
    expect(fmtNum(null)).toBe('—');
    expect(fmtNum(undefined)).toBe('—');
    expect(fmtNum('')).toBe('—');
    expect(fmtInt(null)).toBe('—');
    expect(fmtSec(undefined)).toBe('—');
    expect(fmtPct(null)).toBe('—');
  });

  it('formats integers with thousands separators', () => {
    expect(fmtNum(1234)).toBe('1,234');
    expect(fmtInt(1234)).toBe('1,234');
    expect(fmtInt(2.7)).toBe('3');
  });

  it('formats decimals and converts numeric strings', () => {
    expect(fmtNum(0.123456, 2)).toBe('0.12');
    expect(fmtNum('2.5')).toBe('2.50');
    expect(fmtSec(12.34, 2)).toBe('12.34 s');
  });

  it('uses exponential notation for very small values', () => {
    expect(fmtNum(0.0001)).toBe('1.00e-4');
  });

  it('treats percentages as [0,1] ratios', () => {
    expect(fmtPct(0.1234, 1)).toBe('12.3%');
    expect(fmtPct(1, 0)).toBe('100%');
  });

  it('rejects non-numeric input', () => {
    expect(fmtNum('abc')).toBe('—');
    expect(fmtInt('xyz')).toBe('—');
  });
});

describe('fmtMeanStd', () => {
  it('renders "mean ± std"', () => {
    expect(fmtMeanStd(1.5, 0.25)).toBe('1.500 ± 0.250');
  });

  it('omits the std part when missing', () => {
    expect(fmtMeanStd(0.5, null)).toBe('0.500');
  });

  it('renders em-dash for a missing mean', () => {
    expect(fmtMeanStd(null, 1)).toBe('—');
  });

  it('uses exponential notation for tiny values', () => {
    expect(fmtMeanStd(0.0002, 0.0004)).toBe('2.00e-4 ± 4.00e-4');
  });
});

describe('shortHash / truncate / clamp', () => {
  it('shortens long hashes', () => {
    expect(shortHash('abcdefabcdefabcdefabcdef')).toBe('abcdefabcdef…');
    expect(shortHash('abc')).toBe('abc');
    expect(shortHash(123)).toBe('—');
  });

  it('truncates long strings', () => {
    expect(truncate('x'.repeat(70), 10)).toBe('xxxxxxxxxx…');
    expect(truncate('abc', 10)).toBe('abc');
    expect(truncate(null)).toBe('—');
  });

  it('clamps values into range', () => {
    expect(clamp(5, 0, 10)).toBe(5);
    expect(clamp(-1, 0, 10)).toBe(0);
    expect(clamp(11, 0, 10)).toBe(10);
  });
});

describe('getPath / setPath', () => {
  it('reads nested values by dotted path', () => {
    const cfg = { a: { b: { c: 1 } }, list: [10, 20] };
    expect(getPath(cfg, 'a.b.c')).toBe(1);
    expect(getPath(cfg, 'list.1')).toBe(20);
    expect(getPath(cfg, 'a.x.y')).toBeUndefined();
    expect(getPath(null, 'a')).toBeUndefined();
  });

  it('writes nested values without mutating the source', () => {
    const cfg = { a: { b: 1 }, keep: 'x' };
    const next = setPath(cfg, 'a.deep.value', 42);
    expect((next.a as { b: number; deep?: { value?: number } }).deep?.value).toBe(42);
    expect(next.a.b).toBe(1);
    expect(next.keep).toBe('x');
    expect((cfg.a as { b: number; deep?: unknown }).deep).toBeUndefined();
  });

  it('removes values when set to undefined', () => {
    const cfg = { a: { b: 1, c: 2 } };
    const next = setPath(cfg, 'a.b', undefined);
    expect(next.a).not.toHaveProperty('b');
    expect(next.a.c).toBe(2);
  });
});

describe('parseJsonText', () => {
  it('parses valid JSON', () => {
    const res = parseJsonText('{"a": 1}');
    expect(res).toEqual({ ok: true, value: { a: 1 } });
  });

  it('reports parse errors', () => {
    const res = parseJsonText('{oops');
    expect(res.ok).toBe(false);
  });
});

describe('metricLabel / columnLabel', () => {
  it('uses curated labels when available', () => {
    expect(metricLabel('throughput_rec_s')).toBe('Throughput (rec/s)');
    expect(metricLabel('detection_rate')).toBe('Detection rate (ratio)');
  });

  it('derives labels for unknown metrics with unit suffixes', () => {
    expect(metricLabel('weird_thing_s')).toBe('Weird Thing (s)');
    expect(metricLabel('cost_bytes')).toBe('Cost (bytes)');
  });

  it('title-cases plain column names', () => {
    expect(columnLabel('batch_size')).toBe('Batch Size');
    expect(columnLabel('seed')).toBe('Seed');
  });
});

describe('live session helpers', () => {
  it('detects terminal session statuses', () => {
    expect(isTerminalStatus('finished')).toBe(true);
    expect(isTerminalStatus('error')).toBe(true);
    expect(isTerminalStatus('stopped')).toBe(true);
    expect(isTerminalStatus('running')).toBe(false);
    expect(isTerminalStatus(null)).toBe(false);
  });

  it('finds the nearest speed preset index', () => {
    expect(nearestSpeedIndex(1)).toBe(1);
    expect(nearestSpeedIndex(5)).toBe(3);
    expect(nearestSpeedIndex(null)).toBe(3); // defaults to 5×
  });

  it('formats speed multipliers', () => {
    expect(fmtSpeed(1.23)).toBe('1.2×');
    expect(fmtSpeed(null)).toBe('—');
  });
});

describe('event presentation', () => {
  it('maps event types to badge classes', () => {
    expect(eventClass('record_accepted')).toBe('ev-green');
    expect(eventClass('record_dropped')).toBe('ev-red');
    expect(eventClass('unknown_type')).toBe('ev-slate');
  });

  it('describes typed events', () => {
    const text = describeEvent({
      index: 0,
      time: 1.5,
      type: 'record_generated',
      data: { record: 'abcdefghijabcdefghij', device_id: 'dev-1', counter: 7, malicious: true },
    });
    expect(text).toContain('dev-1');
    expect(text).toContain('#7');
    expect(text).toContain('malicious');
  });

  it('falls back to key=value pairs for unknown events', () => {
    const text = describeEvent({ index: 1, time: 0, type: 'mystery', data: { a: 1, b: 'x' } });
    expect(text).toContain('a=1');
    expect(text).toContain('b=x');
  });
});

describe('status classes', () => {
  it('classifies run statuses', () => {
    expect(runStatusClass('completed')).toBe('badge-green');
    expect(runStatusClass('failed')).toBe('badge-red');
    expect(runStatusClass('queued')).toBe('badge-slate');
    expect(runStatusClass(null)).toBe('badge-slate');
  });

  it('classifies session statuses', () => {
    expect(sessionStatusClass('running')).toBe('badge-green');
    expect(sessionStatusClass('paused')).toBe('badge-amber');
    expect(sessionStatusClass('error')).toBe('badge-red');
  });

  it('classifies batch statuses', () => {
    expect(batchStatusClass('Anchored')).toBe('badge-green');
    expect(batchStatusClass('Detected')).toBe('badge-purple');
    expect(batchStatusClass('Tampered')).toBe('badge-red');
  });

  it('classifies record statuses', () => {
    expect(recordStatusClass('Accepted')).toBe('badge-teal');
    expect(recordStatusClass('Rejected')).toBe('badge-orange');
    expect(recordStatusClass('Unknown')).toBe('badge-slate');
  });
});
