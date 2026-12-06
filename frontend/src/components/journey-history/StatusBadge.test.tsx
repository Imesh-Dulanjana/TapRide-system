import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import StatusBadge from './StatusBadge';

describe('StatusBadge', () => {
  it('shows the journey status text', () => {
    render(<StatusBadge status="COMPLETED" />);
    expect(screen.getByText('COMPLETED')).toBeInTheDocument();
  });

  it('uses the red style for an exception', () => {
    render(<StatusBadge status="EXCEPTION" />);
    expect(screen.getByText('EXCEPTION').className).toContain('text-[#B42323]');
  });
});
