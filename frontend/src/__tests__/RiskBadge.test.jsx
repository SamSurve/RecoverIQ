import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { RiskBadge } from '../components/RiskBadge';

describe('RiskBadge', () => {
  it('renders both text label and semantic class for HIGH, MEDIUM, and LOW bands', () => {
    const { rerender } = render(<RiskBadge band="HIGH" score={92} />);
    const high = screen.getByText(/High risk 92/i);
    expect(high).toBeInTheDocument();
    expect(high.closest('.risk-badge')).toHaveClass('risk-badge--high');

    rerender(<RiskBadge band="MEDIUM" score={48} />);
    const med = screen.getByText(/Medium risk 48/i);
    expect(med.closest('.risk-badge')).toHaveClass('risk-badge--medium');

    rerender(<RiskBadge band="LOW" score={21} />);
    const low = screen.getByText(/Low risk 21/i);
    expect(low.closest('.risk-badge')).toHaveClass('risk-badge--low');
  });

  it('handles missing band gracefully without crashing', () => {
    render(<RiskBadge band={null} score={null} />);
    expect(screen.getByText('Unscored')).toBeInTheDocument();
  });
});
