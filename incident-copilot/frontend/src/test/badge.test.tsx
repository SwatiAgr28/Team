import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SeverityBadge, LevelBadge, RCABadge } from '../components/Badge';

describe('Badge Components', () => {
  it('renders SeverityBadge correctly for all severity levels', () => {
    const { rerender } = render(<SeverityBadge severity="critical" />);
    expect(screen.getByText('CRITICAL')).toBeDefined();

    rerender(<SeverityBadge severity="high" />);
    expect(screen.getByText('HIGH')).toBeDefined();

    rerender(<SeverityBadge severity="medium" />);
    expect(screen.getByText('MEDIUM')).toBeDefined();

    rerender(<SeverityBadge severity="low" />);
    expect(screen.getByText('LOW')).toBeDefined();
  });

  it('renders LevelBadge correctly for log levels', () => {
    const { rerender } = render(<LevelBadge level="ERROR" />);
    expect(screen.getByText('ERROR')).toBeDefined();

    rerender(<LevelBadge level="WARNING" />);
    expect(screen.getByText('WARN')).toBeDefined();

    rerender(<LevelBadge level="INFO" />);
    expect(screen.getByText('INFO')).toBeDefined();
  });

  it('renders RCABadge correctly for different investigation statuses', () => {
    const { rerender } = render(<RCABadge status="done" />);
    expect(screen.getByText('RCA Complete')).toBeDefined();

    rerender(<RCABadge status="running" />);
    expect(screen.getByText('Investigating...')).toBeDefined();

    rerender(<RCABadge status="failed" />);
    expect(screen.getByText('FAILED')).toBeDefined();
  });
});
