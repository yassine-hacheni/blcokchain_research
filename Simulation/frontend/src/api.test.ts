import { describe, expect, it } from 'vitest';
import { ApiError, buildQuery, errorMessage, filtersToQuery, filtersToSpec } from './api';

describe('buildQuery', () => {
  it('returns an empty string for no params', () => {
    expect(buildQuery()).toBe('');
    expect(buildQuery({})).toBe('');
  });

  it('skips null / undefined / empty values', () => {
    expect(buildQuery({ a: 'x', b: null, c: undefined, d: '' })).toBe('?a=x');
  });

  it('stringifies scalar values', () => {
    expect(buildQuery({ seed: 42, flag: true })).toBe('?seed=42&flag=true');
  });
});

describe('filtersToQuery', () => {
  it('converts seed to a number when possible', () => {
    expect(filtersToQuery({ seed: '7' })).toEqual({ seed: 7 });
  });

  it('keeps seed as string when it is not numeric', () => {
    expect(filtersToQuery({ seed: 'abc' })).toEqual({ seed: 'abc' });
  });

  it('passes through other filter keys and drops empties', () => {
    expect(filtersToQuery({ strategy: 'reputation', attack_type: '', subscenario: 's2a' })).toEqual({
      strategy: 'reputation',
      subscenario: 's2a',
    });
  });
});

describe('filtersToSpec', () => {
  it('builds a CompareSpec with numeric seed', () => {
    const spec = filtersToSpec('s2', { seed: '11', strategy: 'periodic', method: 'ewma', subscenario: '' });
    expect(spec).toEqual({ experiment: 's2', seed: 11, strategy: 'periodic', method: 'ewma' });
  });

  it('ignores empty filter values', () => {
    const spec = filtersToSpec('s1', { strategy: '', seed: '' });
    expect(spec).toEqual({ experiment: 's1' });
  });
});

describe('errorMessage', () => {
  it('unwraps ApiError and Error', () => {
    expect(errorMessage(new ApiError(500, 'boom'))).toBe('boom');
    expect(errorMessage(new Error('plain'))).toBe('plain');
    expect(errorMessage('literal')).toBe('literal');
  });
});
