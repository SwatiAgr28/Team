import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { ConfidenceRing } from '../components/ConfidenceRing';

describe('ConfidenceRing Component', () => {
  it('renders percentage and confidence label correctly', () => {
    render(<ConfidenceRing confidence={0.88} />);
    expect(screen.getByText('88%')).toBeDefined();
    expect(screen.getByText('Conf')).toBeDefined();
    expect(screen.getByLabelText('Confidence score: 88%')).toBeDefined();
  });

  it('clamps values cleanly between 0 and 100 percent', () => {
    const { rerender } = render(<ConfidenceRing confidence={1.5} />);
    expect(screen.getByText('100%')).toBeDefined();

    rerender(<ConfidenceRing confidence={-0.2} />);
    expect(screen.getByText('0%')).toBeDefined();
  });

  it('supports custom size and stroke attributes', () => {
    const { container } = render(<ConfidenceRing confidence={0.75} size={96} strokeWidth={8} />);
    const div = container.querySelector('div');
    expect(div?.style.width).toBe('96px');
    expect(div?.style.height).toBe('96px');
  });
});
