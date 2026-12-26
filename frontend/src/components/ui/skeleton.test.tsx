// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { PageSkeleton } from './skeleton';

it('states that the page is loading and draws the blocks it stands in for', () => {
  const { container } = render(<PageSkeleton cards={2} rows={3} />);
  expect(screen.getByRole('status').textContent).toContain('加载中');
  expect(container.querySelectorAll('.animate-pulse')).toHaveLength(9);
});

it('draws no summary card row when asked for none', () => {
  const { container } = render(<PageSkeleton cards={0} />);
  expect(container.querySelectorAll('.animate-pulse')).toHaveLength(6);
});
