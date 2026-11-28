// @vitest-environment jsdom
// Component-level pins for MarketOverview's scheduled-earnings row.
// Iteration 248 gave the overview earnings block a `title` (the CN
// statutory disclosure window, e.g. 年报/一季报披露截止) — a bare date
// under a fixed 「下次财报」label misreads a disclosure DEADLINE as a
// scheduled report date. The title, when present, becomes the row label;
// the US shape (no title) keeps the old label byte-identical.
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MarketOverview } from './MarketOverview'

const info = (overrides: Record<string, unknown> = {}): Record<string, any> => ({
  company_name: '贵州茅台',
  current_price: 1472.36,
  change_percent: 1.2,
  ...overrides,
})

const overview = (summary: Record<string, any>): Record<string, any> => ({
  symbols_analyzed: ['600519'],
  analysis_date: '2026-11-28',
  market_summary: { '600519': summary },
})

describe('MarketOverview scheduled-earnings row', () => {
  it('renders the CN statutory title as the row label', () => {
    render(
      <MarketOverview
        data={overview(
          info({
            earnings: {
              next_earnings_date: '2027-04-30',
              days_until: 153,
              title: '年报/一季报披露截止',
            },
          })
        )}
      />
    )

    expect(screen.getByText('年报/一季报披露截止')).toBeTruthy()
    expect(screen.getByText('2027-04-30')).toBeTruthy()
    expect(screen.getByText(/153 天后/)).toBeTruthy()
    expect(screen.queryByText('下次财报')).toBeNull()
  })

  it('keeps the US label when no title rides the block', () => {
    render(
      <MarketOverview
        data={overview(
          info({ earnings: { next_earnings_date: '2026-12-15', days_until: 17 } })
        )}
      />
    )

    expect(screen.getByText('下次财报')).toBeTruthy()
    expect(screen.getByText('2026-12-15')).toBeTruthy()
    expect(screen.getByText(/17 天后/)).toBeTruthy()
  })

  it('renders no earnings row when the block is absent', () => {
    render(<MarketOverview data={overview(info())} />)

    expect(screen.queryByText('下次财报')).toBeNull()
  })
})
