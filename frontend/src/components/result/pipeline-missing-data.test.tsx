// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PipelineResultPage } from './PipelineResultPage'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

describe('pipeline unavailable decisions', () => {
  it.each([
    ['no_quotes', 'insufficient_data', null, null, '行情数据不可用', '暂无法判断', '暂无'],
    ['all_empty', 'insufficient_data', null, null, '分析数据不足', '暂无法判断', '暂无'],
    ['neutral_hold', 'assessed', 50, 0.5, '信号中性', '当前信号中性', '50.0%'],
    ['risk_limited', 'risk_limited', 80, 0.5, '风险限制', '风险限制，暂不增加暴露', '50.0%'],
    ['real_zero', 'assessed', 0, 0, '零值', '当前信号中性', '0.0%'],
    ['missing_strength', 'assessed', 50, null, '缺失强度', '当前信号中性', '暂无'],
  ])('reads the %s decision from history', async (_state, status, score, confidence, reason, label, strength) => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ status: 404 })
      .mockResolvedValueOnce({ ok: true, json: async () => ({
        result: { symbols: ['A'], report: { executive_summary: `摘要：${reason}` },
          decision: { decisions: { A: {
            symbol: 'A', action: 'hold', decision_status: status, score, confidence, rationale: reason,
          } } } },
      }) }))
    render(<PipelineResultPage threadId="workflow-archive" />)
    expect(await screen.findByText(label)).toBeInTheDocument()
    expect(screen.getByText('规则信号强度', { exact: false, selector: 'p' })).toHaveTextContent(strength)
    expect(screen.getByText(reason)).toBeInTheDocument()
    expect(screen.getByText(`摘要：${reason}`)).toBeInTheDocument()
  })

  it('shows no neutral outlook for unavailable technical analysis', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      symbols: ['A'],
      technical_analysis: { A: { status: 'insufficient_data' } },
      report: { sections: { technical_analysis: {
        overall_outlook: 'neutral', by_symbol: { A: { status: 'insufficient_data' } },
      } } },
    }) }))
    render(<PipelineResultPage threadId="workflow-missing" />)
    expect(await screen.findByText(/行情数据不可用/)).toBeInTheDocument()
    expect(screen.queryByText('中性')).not.toBeInTheDocument()
    expect(screen.queryByText('insufficient_data')).not.toBeInTheDocument()
  })

  it('shows missing sentiment and risk on the archived page', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      symbols: ['A'],
      sentiment_analysis: { overall_sentiment: { sentiment: 'neutral', score: 0, articles_analyzed: 0 } },
      risk_assessment: { overall_risk_level: 'insufficient_data' },
    }) }))
    render(<PipelineResultPage threadId="workflow-missing" />)
    expect(await screen.findByText('市场情绪')).toBeInTheDocument()
    expect(screen.queryByText('中性')).not.toBeInTheDocument()
    expect(screen.queryByText('中等风险')).not.toBeInTheDocument()
    expect(screen.getAllByText('暂无').length).toBeGreaterThanOrEqual(2)
  })

  it.each([-1, 101, true, Number.NaN, Number.POSITIVE_INFINITY])(
    'shows an invalid stored composite score %s as unavailable',
    async (score) => {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
        symbols: ['A'],
        decision: { decisions: { A: {
          symbol: 'A', action: 'hold', decision_status: 'assessed', confidence: 0.5, score,
        } } },
      }) }))
      render(<PipelineResultPage threadId="workflow-old" />)
      const scoreLine = await screen.findByText(/综合评分/)
      expect(scoreLine).toHaveTextContent('综合评分 暂无')
      expect(scoreLine.querySelector('[role="progressbar"]')).toBeNull()
    },
  )

  it('excludes invalid strengths from the displayed and printable portfolio average', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'old', symbols: ['NEG', 'ZERO', 'ONE', 'BOOL', 'MISSING', 'HIGH', 'PART'], query: '',
      decision: { decisions: {
        NEG: { symbol: 'NEG', action: 'buy', score: 50, confidence: -0.5 },
        ZERO: { symbol: 'ZERO', action: 'buy', score: 50, confidence: 0 },
        ONE: { symbol: 'ONE', action: 'buy', score: 50, confidence: 1 },
        BOOL: { symbol: 'BOOL', action: 'buy', score: 50, confidence: true },
        MISSING: { symbol: 'MISSING', action: 'buy', score: 50 },
        HIGH: { symbol: 'HIGH', action: 'buy', score: 50, confidence: 1.5 },
        PART: { symbol: 'PART', action: 'buy', score: 50, confidence: 0.25 },
      }, portfolio_summary: { total_symbols: 7 } },
    }) }))
    render(<PipelineResultPage threadId="old" />)
    const average = await screen.findByText('平均规则信号强度', { exact: false })
    expect(average).toHaveTextContent('42%')
    const rows = screen.getByText('全部标的建议').parentElement!
    for (const symbol of ['NEG', 'BOOL', 'MISSING', 'HIGH']) {
      const row = within(rows).getByText(symbol).closest('div')!
      expect(within(row).getByText('暂无')).toBeInTheDocument()
    }
    expect(within(within(rows).getByText('ZERO').closest('div')!).getByText('0%')).toBeInTheDocument()
    expect(within(within(rows).getByText('ONE').closest('div')!).getByText('100%')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度', { exact: false, selector: 'p' })).toHaveTextContent('暂无')
    fireEvent.click(screen.getByRole('button', { name: '导出 PDF' }))
    expect(print).toHaveBeenCalledOnce()
    expect(average).toHaveTextContent('42%')
  })

  it('shows unavailable average when no portfolio strength is valid', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'old', symbols: ['AAA', 'BBB'], query: '',
      decision: { decisions: {
        AAA: { symbol: 'AAA', action: 'buy', score: 50, confidence: 2 },
        BBB: { symbol: 'BBB', action: 'buy', score: 50, confidence: false },
      }, portfolio_summary: { total_symbols: 2 } },
    }) }))
    render(<PipelineResultPage threadId="old" />)
    expect(await screen.findByText('平均规则信号强度', { exact: false })).toHaveTextContent('暂无')
  })

  it('prints the visible unavailable decision without inventing a signal', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'sample', symbols: ['AAA'], query: '',
      decision: { decisions: {
        AAA: { symbol: 'AAA', action: 'hold', decision_status: 'insufficient_data',
          score: null, confidence: null },
      } },
    }) }))
    render(<PipelineResultPage threadId="sample" />)
    expect(await screen.findByText('暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度', { exact: false })).toHaveTextContent('暂无')
    const button = screen.getByRole('button', { name: '导出 PDF' })
    expect(button).toHaveClass('no-print')
    fireEvent.click(button)
    expect(print).toHaveBeenCalledOnce()
    expect(screen.queryByText('规则信号强度 50%')).not.toBeInTheDocument()
  })

  it('hides unsupported positions and distinguishes missing from neutral and risk limited', async () => {
    const missing = { symbol: 'AAA', action: 'hold', decision_status: 'insufficient_data', score: null,
      confidence: 0, position_size: { percentage_of_portfolio: 5 }, price_targets: { current: 10, target: 12 } }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'sample', symbols: ['AAA', 'BBB', 'CCC'], query: '',
      decision: {
        decisions: {
          AAA: missing,
          BBB: { symbol: 'BBB', action: 'hold', decision_status: 'assessed', confidence: 0.5, score: 50 },
          CCC: { symbol: 'CCC', action: 'hold', decision_status: 'risk_limited', confidence: 0.5, score: 70 },
        },
        portfolio_summary: { total_symbols: 3, buy_recommendations: 0, hold_recommendations: 3, sell_recommendations: 0, avg_confidence: 0.333 },
      },
    }) }))
    render(<PipelineResultPage threadId="sample" />)
    expect(await screen.findAllByText('暂无法判断')).toHaveLength(2)
    expect(screen.getByText('1 暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('1 风险限制')).toBeInTheDocument()
    expect(screen.getByText('1 持有')).toBeInTheDocument()
    expect(screen.queryByText(/建议仓位|目标价/)).not.toBeInTheDocument()
    expect(screen.getByText('平均规则信号强度', { exact: false })).toHaveTextContent('50%')
  })

  it('does not classify a legacy null-score decision as a hold', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'old', symbols: ['AAA', 'BBB'], query: '',
      decision: { decisions: {
        AAA: { symbol: 'AAA', action: 'hold', score: null, confidence: 0,
          position_size: { percentage_of_portfolio: 5 }, price_targets: { current: 10, target: 12 } },
        BBB: { symbol: 'BBB', action: 'hold', score: 0, confidence: 0 },
      }, portfolio_summary: { total_symbols: 2, buy_recommendations: 0, hold_recommendations: 2,
        sell_recommendations: 0, avg_confidence: 0 } },
    }) }))
    render(<PipelineResultPage threadId="old" />)
    expect(await screen.findByText('1 暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('1 持有')).toBeInTheDocument()
    expect(screen.queryByText(/建议仓位|目标价/)).not.toBeInTheDocument()
    expect(screen.getByText('平均规则信号强度', { exact: false })).toHaveTextContent('0%')
  })

  it('hides hypothetical entry levels and size when risk is limiting exposure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'risk', symbols: ['AAA'], query: '',
      decision: { decisions: { AAA: { symbol: 'AAA', action: 'hold', decision_status: 'risk_limited',
        score: 80, confidence: 0.5, position_size: { percentage_of_portfolio: 15 },
        price_targets: { current: 100, target: 130, stop_loss: 80 } } } },
    }) }))
    render(<PipelineResultPage threadId="risk" />)
    expect(await screen.findByText('风险限制，暂不增加暴露')).toBeInTheDocument()
    expect(screen.queryByText(/建议仓位|目标价|止损价/)).not.toBeInTheDocument()
  })

  it('does not turn unrecognized action substrings into buys or sells', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      thread_id: 'unknown', symbols: ['AAA', 'BBB', 'CCC'], query: '',
      decision: { decisions: {
        AAA: { symbol: 'AAA', action: 'do_not_buy', score: 90, confidence: 0.9,
          position_size: { percentage_of_portfolio: 10 }, price_targets: { current: 100, target: 120 } },
        BBB: { symbol: 'BBB', action: 'do_not_sell', score: 20, confidence: 0.3 },
        CCC: { symbol: 'CCC', action: 'moderate_buy', score: 60, confidence: 0.6 },
      }, portfolio_summary: { total_symbols: 3 } },
    }) }))
    render(<PipelineResultPage threadId="unknown" />)
    expect(await screen.findByText('2 暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('1 买入或加仓')).toBeInTheDocument()
    expect(screen.getByText('0 卖出或减仓')).toBeInTheDocument()
    expect(screen.queryByText(/建议仓位|目标价/)).not.toBeInTheDocument()
    expect(screen.getByText('平均规则信号强度', { exact: false })).toHaveTextContent('60%')
  })
})
