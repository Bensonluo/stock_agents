// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PipelineResultPage } from './PipelineResultPage'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('pipeline unavailable decisions', () => {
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
})
