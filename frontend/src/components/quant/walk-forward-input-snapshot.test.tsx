// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { WalkForwardInputSnapshot } from './WalkForwardInputSnapshot'
import type { QuantDataMeta, WalkForwardInputSnapshot as Snapshot } from '@/lib/quant-api'

const sample: Snapshot = {
  schema_version: '1.0',
  panel_fingerprint: 'abcdef012345',
  panel_fingerprint_version: 'stock-agents-walkforward-panel-v1',
  market: 'us',
  symbols: ['AAPL', 'MSFT'],
  start: '2024-01-01',
  end: '2025-01-01',
  bars: 252,
  walkforward_config: { train_bars: 160 },
  backtest_config: { initial_cash: 100000 },
  resolved_cost_model: { slippage_rate: 0.0005 },
  resolved_execution: { lot_size: 1 },
  candidate_configurations: { defensive: { cov_window: 120 } },
  estimate_pbo: false,
  code_version: null,
  caveat: 'not archived',
}

describe('walk-forward input snapshot', () => {
  it('discloses capped daily field gaps and exports their actual dates', () => {
    const fieldCoverage: NonNullable<Snapshot['field_coverage']> = {
      denominator: 'aligned_panel_dates_and_loaded_symbols', panel_dates: 252, symbols: 2,
      fields: [{ field: 'open', status: 'available', rule: 'positive', invalid_cells: 4 },
        { field: 'amount', status: 'not_provided', invalid_cells: null }],
      invalid_cells: 4, events_returned: 1, events_omitted: 3,
      event_order: 'field_then_date_then_panel_symbol_order',
      events: [{ field: 'open', date: '2024-01-02', symbol: 'AAPL', reason: 'nonfinite' }],
      caveat: 'aligned dates are not an exchange calendar',
    }
    render(<WalkForwardInputSnapshot snapshot={{ ...sample, field_coverage: fieldCoverage }} />)
    const note = screen.getByRole('note', { name: '逐字段行情覆盖', hidden: true })
    expect(note).toHaveTextContent('4 个无效数据格')
    expect(note).toHaveTextContent('另有 3 个未列出')
    expect(note).toHaveTextContent('未提供：amount')
    const link = screen.getByRole('link', { name: '下载输入记录', hidden: true })
    const exported = JSON.parse(decodeURIComponent(link.getAttribute('href')!.split(',')[1]))
    expect(exported.field_coverage).toEqual(fieldCoverage)
  })

  it('states identification, limits and exports the same settings', () => {
    render(<WalkForwardInputSnapshot snapshot={sample} />)
    expect(screen.getByText(/2024-01-01 至 2025-01-01/)).toHaveTextContent('252 根行情')
    expect(screen.getByText(/数据指纹/)).toHaveTextContent('abcdef012345')
    expect(screen.getByText(/无法保证重新运行/)).toBeInTheDocument()
    const link = screen.getByRole('link', { name: '下载输入记录', hidden: true })
    const href = link.getAttribute('href')
    expect(href).toMatch(/^data:application\/json/)
    const exported = JSON.parse(decodeURIComponent(href!.split(',')[1]))
    expect(exported.panel_fingerprint).toBe(sample.panel_fingerprint)
    expect(exported.data_coverage).toBeNull()
    expect(exported.data_coverage_note).toContain('未提供')
    expect(screen.getByText('本次结果未提供数据覆盖和来源信息。')).toBeInTheDocument()
    expect(screen.getByText(/不能据此判断策略因子是否等价/)).toBeInTheDocument()
  })

  it('allows old results with no snapshot', () => {
    const { container } = render(<WalkForwardInputSnapshot />)
    expect(container).toBeEmptyDOMElement()
  })

  it('states when a custom candidate configuration was not captured', () => {
    render(<WalkForwardInputSnapshot snapshot={{
      ...sample,
      candidate_configurations: { custom: null },
      candidate_configurations_incomplete: ['custom'],
    }} />)
    expect(screen.getByText(/部分候选的配置未能记录/)).toHaveTextContent('custom')
  })

  it('exports available coverage and limitations without copying raw provider errors', () => {
    const dataMeta: QuantDataMeta = {
      market: 'cn',
      bars: 252,
      loaded_symbols: ['600001'],
      failed_symbols: ['600002'],
      membership: {
        universe: 'cn_csi300_index',
        index_code: '000300',
        source: 'index_source',
        as_of: '2026-01-01',
        point_in_time: false,
        members: 300,
        fetched_at: '2026-01-02',
        cache_age_hours: 0,
        members_stale: false,
        stale_reason: null,
        sector_source: 'sector_source',
        sector_fetched_at: '2026-01-02',
        sector_coverage: 0.98,
        sector_count: 25,
        sector_collisions: 0,
        industries_answered: 25,
        sectors_stale: false,
        sector_stale_reason: null,
        caveat: 'latest membership has survivorship bias',
      },
      fundamentals: {
        enabled: true,
        pit_lag_days: 1,
        loaded_symbols: ['600001'],
        failed_symbols: ['600002'],
        market_caps_symbols: ['600001'],
        fields: ['roe_ttm'],
        restated_records_count: 1,
        restatement_caveat: 'historical restatements are not versioned',
      },
    }
    const withRawError = { ...dataMeta, failed_reasons: { '600002': 'private error' } }
    render(<WalkForwardInputSnapshot snapshot={sample} dataMeta={withRawError} />)
    const link = screen.getByRole('link', { name: '下载输入记录', hidden: true })
    const exported = JSON.parse(decodeURIComponent(link.getAttribute('href')!.split(',')[1]))
    expect(exported.data_coverage.failed_symbols).toEqual(['600002'])
    expect(exported.data_coverage.membership.source).toBe('index_source')
    expect(exported.data_coverage.membership.point_in_time).toBe(false)
    expect(exported.data_coverage.membership.caveat).toContain('survivorship')
    expect(exported.data_coverage.fundamentals.restatement_caveat).toContain('not versioned')
    expect(exported.data_coverage.fundamentals.failed_symbols).toEqual(['600002'])
    expect(exported.data_coverage).not.toHaveProperty('failed_reasons')
    expect(exported.data_coverage_note).toContain('逐标的行情供应商未在此记录中提供')
  })

  it('shows bounded per-symbol close coverage and preserves it in the export', () => {
    const coverage: NonNullable<Snapshot['close_coverage']> = {
      denominator: 'aligned_panel_dates',
      panel_dates: 252,
      symbols_total: 1012,
      symbols_returned: 1000,
      symbols_omitted: 12,
      ranking: 'most_missing_or_invalid_first_then_symbol',
      caveat: 'panel union is not an exchange calendar',
      rows: Array.from({ length: 1000 }, (_, i) => ({
        symbol: `STOCK${i}`,
        panel_dates: 252,
        valid_closes: i === 0 ? 0 : i < 11 ? 250 : 252,
        missing_or_nonfinite_closes: i === 0 ? 252 : i < 11 ? 1 : 0,
        nonpositive_closes: i > 0 && i < 11 ? 1 : 0,
        first_valid_close_date: i === 0 ? null : '2024-01-02',
        last_valid_close_date: i === 0 ? null : '2025-01-01',
      })),
    }
    render(<WalkForwardInputSnapshot snapshot={{ ...sample, close_coverage: coverage }} />)
    const note = screen.getByRole('note', { name: '收盘价覆盖情况', hidden: true })
    expect(note).toHaveTextContent('面板共 252 个日期')
    expect(note).toHaveTextContent('另有 12 只未记录')
    expect(note).toHaveTextContent('并非交易所交易日历')
    expect(note).toHaveTextContent('无法证明停牌或上市、退市日期')
    expect(note).toHaveTextContent('STOCK0 · 有效 0/252 · 缺失或非有限 252')
    expect(note).toHaveTextContent('首末有效日期 暂无 至 暂无')
    expect(note).toHaveTextContent('STOCK9')
    expect(note).not.toHaveTextContent('STOCK10')
    expect(note).toHaveTextContent('另有 1 只未在此展开')
    const link = screen.getByRole('link', { name: '下载输入记录', hidden: true })
    const exported = JSON.parse(decodeURIComponent(link.getAttribute('href')!.split(',')[1]))
    expect(exported.close_coverage).toEqual(coverage)
  })
})
