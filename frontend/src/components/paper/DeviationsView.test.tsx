// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { DeviationTable } from './DeviationsView'

it('shows target, holding, reason and pending review', () => {
  render(<DeviationTable rows={[{ symbol: '600000', target_weight: '0.25', allocated_shares: 100, final_shares: 0, status: 'pending_review', reasons: [{ code: 'risk_gate', detail: 'limit' }] }]} />)
  expect(screen.getByText('600000')).toBeTruthy()
  expect(screen.getByText('0.25')).toBeTruthy()
  expect(screen.getByText(/待排查/)).toBeTruthy()
  expect(screen.getByText(/风控拒绝/)).toBeTruthy()
})
