// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { InboxItem } from '@/lib/workbench-api'
import { InboxCard } from './InboxCard'

const item: InboxItem = {
  id: '1', kind: 'review', status: 'open', rank: 1, group_key: '1',
  watch_item_id: 'w', market: 'CN', symbol: '600000', title: '提醒', summary: '',
  occurred_at: '2026-01-01', visible_at: '2026-01-01', snoozed_until: null,
  affected_count: 1, check_id: null, review_id: null, conditions: [], data_problem: null, actions: [],
}

describe('待办链接', () => {
  it('opens the portfolio for a risk reminder', () => {
    render(<InboxCard item={{ ...item, kind: 'risk_limit', watch_item_id: null, evidence: { limit_id: 'l', portfolio_id: 'p' } }} />)
    expect(screen.getByRole('link', { name: '提醒' })).toHaveAttribute('href', '/portfolio?portfolio_id=p&limit_id=l')
  })
  it('opens the review when it has a check', () => {
    render(<InboxCard item={{ ...item, check_id: 'check/1' }} />)
    expect(screen.getByRole('link', { name: '提醒' })).toHaveAttribute('href', '/reviews/check%2F1')
  })
  it('leaves an item without a target unlinked', () => {
    render(<InboxCard item={{ ...item, watch_item_id: null }} />)
    expect(screen.getByText('提醒')).toBeInTheDocument()
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })
})
