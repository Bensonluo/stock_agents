// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { QuantDataMeta } from '@/lib/quant-api'
import { metricsCsv } from '@/lib/metric-csv'
import { researchDataDisclosure } from '@/lib/research-data-disclosure'
import { ResearchDataCoverageNote } from './ResearchDataCoverageNote'

afterEach(cleanup)
const meta: QuantDataMeta = {
  market: 'cn', bars: 200, start: '2024-01-01', end: '2024-12-31',
  loaded_symbols: ['600000', '600001'], failed_symbols: ['600002'],
  fundamentals: {
    enabled: true, pit_lag_days: 1, loaded_symbols: ['600000'], failed_symbols: ['600001'],
    market_caps_symbols: ['600000'], fields: [], restated_records_count: 0,
    restatement_caveat: 'restatement, not versioned',
  },
}

describe('research data coverage', () => {
  it('states the actual panel bounds, failed names and the per-symbol limitation', () => {
    render(<ResearchDataCoverageNote dataMeta={meta} />)
    const note = screen.getByRole('note', { name: '行情覆盖' })
    expect(note).toHaveTextContent('2024-01-01 至 2024-12-31')
    expect(note).toHaveTextContent('加载 2 只 · 未加载 1 只')
    expect(note).toHaveTextContent('600002')
    expect(note).toHaveTextContent('不代表每只股票在每一天都有数据')
  })

  it('exports data coverage and restatement alongside the metrics', () => {
    const csv = metricsCsv([{ title: 'Returns', cards: [{ label: 'Total Return', value: '1%' }] }], researchDataDisclosure(meta))
    expect(csv).toContain('数据范围,行情面板范围,2024-01-01 至 2024-12-31')
    expect(csv).toContain('数据范围,财报覆盖,1/2 只，公告日后 1 天可见')
    expect(csv).toContain('数据范围,财报重述,"restatement, not versioned"')
  })

  it('retains index membership limits and coverage in the export', () => {
    const indexMeta = {
      ...meta,
      membership: {
        index_code: '000300', as_of: '2026-11-28', point_in_time: false,
        sector_coverage: 0.75, members_stale: true, sectors_stale: false,
      },
    } as QuantDataMeta
    const csv = metricsCsv([], researchDataDisclosure(indexMeta))
    expect(csv).toContain('数据范围,指数名单日期,2026-11-28')
    expect(csv).toContain('数据范围,行业分类覆盖,75%')
    expect(csv).toContain('数据范围,名单状态,名单未能刷新')
    expect(csv).toContain('幸存者偏差')
  })
})
