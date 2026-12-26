// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { EvidenceIndexSection } from './EvidenceIndex'

const record = (overrides: Record<string, unknown> = {}) => ({
  metric_id: 'AAPL.technical.rsi_daily_14.2026-12-18',
  name: 'rsi_daily_14',
  value: 45.3931,
  unit: 'USD',
  as_of: '2026-12-18T00:00:00Z',
  source: 'market_data_history',
  formula: 'mean(daily_close, 20)',
  ...overrides,
})

const index = {
  AAPL: [record(), record({ metric_id: 'b', name: 'sma_daily_20', value: 344.898 })],
  MSFT: [record({ metric_id: 'm', name: 'msft_roe', value: 1.4 })],
}

describe('EvidenceIndexSection', () => {
  it('states a count per symbol and opens the records on click', () => {
    render(<EvidenceIndexSection evidenceIndex={index} />)
    expect(screen.getByRole('button', { name: /AAPL · 2 条证据/ })).toBeInTheDocument()
    expect(screen.getByText('rsi_daily_14')).not.toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: /AAPL · 2 条证据/ }))
    expect(screen.getByText('rsi_daily_14')).toBeInTheDocument()
    expect(screen.getByText('sma_daily_20')).toBeInTheDocument()
    expect(screen.getAllByText('mean(daily_close, 20)').filter((node) => !node.closest('[hidden]'))).toHaveLength(2)
    expect(screen.getByText('msft_roe')).not.toBeVisible()
  })

  it('keeps only the symbol it is asked for', () => {
    render(<EvidenceIndexSection evidenceIndex={index} only="MSFT" />)
    expect(screen.getByRole('button', { name: /MSFT · 1 条证据/ })).toBeInTheDocument()
    screen.getAllByText('AAPL · 2 条证据').forEach((node) => expect(node).not.toBeVisible())
  })

  it('reads a note record as its sentence instead of an empty row', () => {
    render(
      <EvidenceIndexSection
        evidenceIndex={{ 600000: [{ source: 'data_availability', note: '已有分析结果，但这次运行没有留下逐项证据记录，数字无法逐条溯源。' }] }}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /600000 · 1 条证据/ }))
    expect(screen.getByText(/已有分析结果，但这次运行没有留下逐项证据记录/)).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('names the columns and keeps its heading once a record is open', () => {
    render(<EvidenceIndexSection evidenceIndex={index} title="证据" />)
    expect(screen.getByRole('heading', { name: '证据' })).toBeInTheDocument()
    // The icon sits beside the title, as on the other cards, and leaves the heading's name.
    expect(screen.getByRole('heading', { name: '证据' }).querySelector('svg')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /AAPL · 2 条证据/ }))
    expect(screen.getByRole('columnheader', { name: '截至' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: '截至' }).textContent).toBe('截至')
    expect(screen.queryByRole('columnheader', { name: 'as_of' })).not.toBeInTheDocument()
    // A record's time stamp reads to the minute, without seconds, fractions and the zone letter.
    expect(screen.getAllByRole('cell', { name: '2026-12-18 00:00' }).length).toBeGreaterThan(0)
    expect(screen.queryByText('2026-12-18T00:00:00Z')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '证据' })).toBeInTheDocument()
    expect(screen.getByText('每个数字可溯源：指标当次的数值、时间、来源与公式。')).toBeInTheDocument()
  })

  it('mounts all records for print, including those hidden by the symbol filter', () => {
    render(<EvidenceIndexSection evidenceIndex={index} only="MSFT" />)
    const first = screen.getByText('rsi_daily_14')
    expect(first).not.toBeVisible()
    expect(first.closest('.print-evidence[hidden]')).not.toBeNull()
    expect(screen.getAllByText('2026-12-18 00:00')).toHaveLength(3)
    expect(screen.getByText('AAPL.technical.rsi_daily_14.2026-12-18')).toBeInTheDocument()
  })

  it('reads nothing when the index states no symbol', () => {
    const { container } = render(<EvidenceIndexSection evidenceIndex={{}} />)
    expect(container.textContent).toBe('')
  })
})
