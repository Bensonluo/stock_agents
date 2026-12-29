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

it('shows missing price and change as unavailable but preserves real zero', () => {
  const { rerender } = render(<MarketOverview data={overview(info({ current_price: null, change_percent: null }))} />)
  expect(screen.getAllByText('暂无')).toHaveLength(2)
  expect(screen.queryByText('$-')).not.toBeInTheDocument()
  expect(screen.queryByText('+-%')).not.toBeInTheDocument()
  rerender(<MarketOverview data={overview(info({ current_price: 0, change_percent: 0 }))} />)
  expect(screen.getByText('¥0.00')).toBeInTheDocument()
  expect(screen.queryByText('$0.00')).not.toBeInTheDocument()
  expect(screen.getByText('+0.00%')).toBeInTheDocument()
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

// Iteration 253 gave the overview two computed leaves (week_52_position,
// volume_ratio) derived from the snapshot's sibling keys — the frontend
// must render them instead of leaving the reader to hand-compute band
// position from raw keys. Same wire-loose discipline as the earnings row:
// absent leaf → no cell.
describe('MarketOverview computed context leaves', () => {
  const leaved = info({
    week_52_position: 0.7706,
    '52_week_high': 1568.0,
    '52_week_low': 1151.01,
    volume_ratio: 1.094,
  })

  it('renders band edges with the position and the volume ratio', () => {
    render(<MarketOverview data={overview(leaved)} />)

    expect(screen.getByText('52周区间')).toBeTruthy()
    expect(screen.getByText('1151.01–1568.00 · 77.1%')).toBeTruthy()
    expect(screen.getByText('今量/均量')).toBeTruthy()
    expect(screen.getByText('1.09×')).toBeTruthy()
  })

  it('renders a bare position percent when band edges are missing', () => {
    render(<MarketOverview data={overview(info({ week_52_position: 1.023 }))} />)

    expect(screen.getByText('52周区间')).toBeTruthy()
    expect(screen.getByText('102.3%')).toBeTruthy()
  })

  it('renders no context cells when both leaves are absent', () => {
    render(<MarketOverview data={overview(info())} />)

    expect(screen.queryByText('52周区间')).toBeNull()
    expect(screen.queryByText('今量/均量')).toBeNull()
  })
})
