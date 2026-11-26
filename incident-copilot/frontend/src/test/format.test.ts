import { describe, it, expect } from 'vitest';
import {
  formatRelativeTime,
  formatDuration,
  formatNumber,
  formatPercent,
  formatUsd,
  formatDateTime,
  formatUtcIso,
  getSeverityBadge,
  getLevelBadge,
  getConfidenceColor,
} from '../lib/format';

describe('Format Utility Functions', () => {
  it('formats numbers with thousand separators', () => {
    expect(formatNumber(1234)).toBe('1,234');
    expect(formatNumber(1234567)).toBe('1,234,567');
    expect(formatNumber(0)).toBe('0');
    expect(formatNumber(null)).toBe('0');
  });

  it('formats percentages correctly', () => {
    expect(formatPercent(12.3)).toBe('12.3%');
    expect(formatPercent(100)).toBe('100.0%');
    expect(formatPercent(0)).toBe('0.0%');
    expect(formatPercent(null)).toBe('0%');
  });

  it('formats USD currency values properly', () => {
    expect(formatUsd(0.0024)).toBe('$0.00240');
    expect(formatUsd(12.5)).toBe('$12.50');
    expect(formatUsd(0)).toBe('$0.00');
    expect(formatUsd(null)).toBe('$0.00');
  });

  it('formats durations in seconds and minutes', () => {
    expect(formatDuration(45)).toBe('45s');
    expect(formatDuration(125)).toBe('2m 5s');
    expect(formatDuration(3665)).toBe('1h 1m');
    expect(formatDuration(0)).toBe('0s');
    expect(formatDuration(null)).toBe('—');
  });

  it('formats relative time safely', () => {
    const now = Date.now();
    const tenSecsAgo = new Date(now - 10000).toISOString();
    expect(formatRelativeTime(tenSecsAgo, now)).toBe('10s ago');

    const twoMinsAgo = new Date(now - 120000).toISOString();
    expect(formatRelativeTime(twoMinsAgo, now)).toBe('2m ago');

    expect(formatRelativeTime(null)).toBe('—');
    expect(formatRelativeTime('invalid-date')).toBe('—');
  });

  it('formats ISO timestamps to UTC and local format', () => {
    const iso = '2026-11-22T10:30:00.000Z';
    expect(formatUtcIso(iso)).toBe('2026-11-22T10:30:00.000Z');
    expect(formatDateTime(iso)).not.toBe('—');
    expect(formatDateTime(null)).toBe('—');
  });

  it('returns appropriate severity badge styling classes', () => {
    expect(getSeverityBadge('low').label).toBe('LOW');
    expect(getSeverityBadge('medium').label).toBe('MEDIUM');
    expect(getSeverityBadge('high').label).toBe('HIGH');
    expect(getSeverityBadge('critical').label).toBe('CRITICAL');
  });

  it('returns appropriate log level badge styling classes', () => {
    expect(getLevelBadge('ERROR').label).toBe('ERROR');
    expect(getLevelBadge('WARNING').label).toBe('WARN');
    expect(getLevelBadge('INFO').label).toBe('INFO');
  });

  it('returns correct confidence color based on threshold brackets', () => {
    expect(getConfidenceColor(0.85)).toBe('#34D399'); // high confidence (green)
    expect(getConfidenceColor(0.65)).toBe('#FBBF24'); // medium confidence (amber)
    expect(getConfidenceColor(0.40)).toBe('#F87171'); // low confidence (red)
  });
});
