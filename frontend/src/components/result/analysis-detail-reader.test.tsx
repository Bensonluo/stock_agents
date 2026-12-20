// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { fireEvent } from '@testing-library/react'
import { AnalysisDetail } from './AnalysisDetail'
import { detailReader, fundamentalDetailSource } from './analysis-detail-reader'

const technical = {
  AAPL: {
    symbol: 'AAPL',
    status: 'available',
    as_of: '2026-12-18T00:00:00+00:00',
    freshness: { as_of: '2026-12-18', age_days: 1, stale: false },
    current_price: 337.76,
    indicators: {
      sma_20: 344.898,
      sma_50: 345.367,
      sma_200: 310.2596,
      rsi: 45.3931,
      macd: { macd: -4.1936, signal: -1.981, histogram: -2.2126 },
      // 已是百分数(2.2 = 2.2%),不是比率
      atr_pct: 2.2007,
      adx: 19.7605,
      volume_ratio: 2.9542,
    },
    signals: {
      trend: 'strong_bearish',
      trend_strength: 'weak',
      rsi: 'neutral',
      macd: 'bearish',
      bollinger: 'neutral',
      volume: 'high',
    },
    support: { s1: 326.57 },
    resistance: { r1: 354.05, r2: 381.3 },
  },
}

const fundamental = {
  AAPL: {
    symbol: 'AAPL',
    profitability: { score: 100, rating: 'excellent', details: { roe: 1.42257, profit_margin: 0.27604 } },
    valuation: { score: 10, rating: 'very_poor', details: { pe_ratio: 36.59372, pb_ratio: 43.791 } },
    financial_health: { score: 60, rating: 'good', details: { debt_to_equity: 0.84286 } },
    growth: { score: 80, rating: 'excellent', status: 'available', details: { revenue_growth: 0.117 } },
    overall_score: { score: 61, rating: 'good', status: 'complete' },
    recommendation: 'buy',
    quality: { status: 'available', revenue_cagr: 0.077, cfo_to_net_income: 1.0978 },
  },
}

describe('detailReader', () => {
  it('reads a technical block as labelled rows and leaves the bookkeeping keys out', () => {
    const rows = detailReader('technical', technical)?.[0].rows ?? []
    const read = Object.fromEntries(rows.map((row) => [row.label, row.value]))
    expect(read['趋势']).toBe('强势看跌（走势偏弱）')
    expect(read['指标信号']).toBe('RSI 中性 · MACD 看跌 · 布林带 中性 · 成交量 放量')
    expect(read['现价']).toBe('337.76')
    expect(read['20日均线']).toBe('344.90')
    expect(read['RSI(14)']).toBe('45.4')
    expect(read['MACD']).toBe('-4.19（信号 -1.98）')
    expect(read['ATR 占比']).toBe('2.2%')
    expect(read['支撑']).toBe('326.57')
    expect(read['阻力']).toBe('354.05 / 381.30')
    expect(Object.keys(read).some((label) => /symbol|status|as of|freshness/i.test(label))).toBe(false)
  })

  it('reads a fundamental block: the component scores, the metrics on their own scale', () => {
    const rows = detailReader('fundamental', fundamental)?.[0].rows ?? []
    const read = Object.fromEntries(rows.map((row) => [row.label, row.value]))
    expect(read['综合评分']).toBe('61 · 良好')
    expect(read['建议']).toBe('买入')
    expect(read['盈利能力']).toBe('100 · 优秀')
    expect(read['估值']).toBe('10 · 很弱')
    expect(read['净资产收益率']).toBe('142.3%')
    expect(read['净利率']).toBe('27.6%')
    expect(read['市盈率']).toBe('36.59')
    expect(read['营收增长']).toBe('11.7%')
    expect(read['负债权益比']).toBe('0.84')
    expect(read['营收复合增速']).toBe('7.7%')
  })

  it('reads a fundamental block the report states flat, the way a real report carries it', () => {
    const rows = detailReader('fundamental', {
      AAPL: {
        overall_score: 61,
        rating: 'good',
        recommendation: 'buy',
        profitability: 'excellent',
        profitability_score: 100,
        profitability_details: { roe: 1.42257 },
        valuation: 'very_poor',
        valuation_score: 10,
        valuation_details: { pe_ratio: 36.59372 },
        financial_health: 'good',
        financial_health_score: 60,
        financial_health_details: { debt_to_equity: 0.84286 },
        growth: { score: 80, rating: 'excellent', details: { revenue_growth: 0.117 } },
        quality: { status: 'available', revenue_cagr: 0.077, cfo_to_net_income: 1.0978 },
      },
    })?.[0].rows ?? []
    const read = Object.fromEntries(rows.map((row) => [row.label, row.value]))
    expect(read['盈利能力']).toBe('100 · 优秀')
    expect(read['估值']).toBe('10 · 很弱')
    expect(read['财务健康']).toBe('60 · 良好')
    expect(read['成长']).toBe('80 · 优秀')
    expect(read['净资产收益率']).toBe('142.3%')
    expect(read['市盈率']).toBe('36.59')
    expect(read['负债权益比']).toBe('0.84')
    expect(read['营收增长']).toBe('11.7%')
    expect(read['营收复合增速']).toBe('7.7%')
  })

  it('reads the fundamental block the report states, which carries the quality readings the analysis block lacks', () => {
    const analysis = { AAPL: { overall_score: { score: 61 }, quality: { revenue_trend: { periods: ['2024-09-30'] } } } }
    const stated = { AAPL: { ...analysis.AAPL, quality: { status: 'available', revenue_cagr: 0.077 } } }
    expect(fundamentalDetailSource(stated, analysis)).toBe(stated)
    expect(fundamentalDetailSource({}, analysis)).toBe(analysis)
    const rows = detailReader('fundamental', fundamentalDetailSource(stated, analysis))?.[0].rows ?? []
    expect(rows.map((row) => row.label)).toContain('营收复合增速')
  })

  it('keeps the metrics of one component together: the debt ratios before the growth rates', () => {
    const labels = (detailReader('fundamental', fundamental)?.[0].rows ?? []).map((row) => row.label)
    expect(labels.slice(labels.indexOf('市净率') + 1)).toEqual([
      '负债权益比',
      '营收增长',
      '营收复合增速',
      '经营现金流 / 净利润',
    ])
  })

  it('reads nothing for a block it has no reading of', () => {
    expect(detailReader('technical', { AAPL: { symbol: 'AAPL', status: 'insufficient_data' } })).toBeNull()
    expect(detailReader('other', technical)).toBeNull()
  })
})

it('explains missing technical data instead of exposing its status key', () => {
  render(<AnalysisDetail kind="technical" data={{ AAPL: { status: 'insufficient_data' } }} expanded={false} onToggle={vi.fn()} />)
  expect(screen.getByText('⚠ 行情数据不可用（历史数据不足），未生成技术分析')).toBeInTheDocument()
  expect(screen.queryByText('insufficient_data')).not.toBeInTheDocument()
})

it('states that empty fundamental data has no recommendation', () => {
  render(<AnalysisDetail kind="fundamental" data={{ AAPL: { rating: 'insufficient_data', recommendation: null } }} expanded={false} onToggle={vi.fn()} />)
  expect(screen.getByText('基本面数据不足，暂无建议')).toBeInTheDocument()
})

describe('AnalysisDetail with a reading', () => {
  it('shows the reading first and keeps the raw fields behind a toggle', () => {
    const onToggle = vi.fn()
    render(<AnalysisDetail kind="technical" data={technical} expanded={false} onToggle={onToggle} />)
    expect(screen.getByText('20日均线')).toBeInTheDocument()
    expect(screen.queryByText('status')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /原始字段/ }))
    expect(onToggle).toHaveBeenCalled()
  })

  it('lists every raw field once expanded', () => {
    render(<AnalysisDetail kind="technical" data={technical} expanded onToggle={() => {}} />)
    expect(screen.getAllByText('20日均线').length).toBeGreaterThan(0)
    expect(screen.getByText('status')).toBeInTheDocument()
  })
})
