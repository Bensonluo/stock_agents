// @vitest-environment jsdom
import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PipelineResultPage } from './PipelineResultPage'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const displayed = {
  action: 'hold', decision_status: 'assessed', confidence: 0.5,
  composite_score: 50, reasoning: '由已有证据得出中性判断。',
}

function openHistory(result: object) {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce({ status: 404 })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ result, created_at: '2026-01-01' }) }))
  render(<PipelineResultPage threadId="workflow-legacy" />)
}

describe('pipeline legacy decisions', () => {
  it.each([
    ['top-level map', { decisions: { TEST: displayed } }],
    ['top-level list', { decisions: [{ symbol: 'TEST', ...displayed }] }],
    ['report by-symbol', { report: { sections: { recommendations: { by_symbol: { TEST: displayed } } } } }],
  ])('renders the stored %s recommendation without inventing optional fields', async (_shape, legacy) => {
    openHistory({ symbols: ['TEST'], ...legacy })
    const title = await screen.findByRole('heading', { name: '当前信号中性' })
    const card = title.closest<HTMLElement>('[class*="border-2"]')!
    expect(within(card).getByText('规则信号强度', { exact: false })).toHaveTextContent('50.0%')
    expect(within(card).getByText('综合评分', { exact: false })).toHaveTextContent('50 / 100')
    expect(within(card).getByText('由已有证据得出中性判断。')).toBeInTheDocument()
    expect(within(card).queryByText('当前价格')).not.toBeInTheDocument()
    expect(within(card).queryByText('建议仓位', { exact: false })).not.toBeInTheDocument()
    expect(within(card).queryByRole('progressbar')).not.toBeInTheDocument()
  })

  it('keeps a nested decision ahead of conflicting legacy shapes and discloses the conflict', async () => {
    openHistory({
      symbols: ['TEST'],
      decision: { decisions: { TEST: { symbol: 'TEST', action: 'hold', decision_status: 'assessed', confidence: 0.5, score: 50, rationale: '原判断' } } },
      decisions: { TEST: { action: 'sell', confidence: 0.5 } },
      report: { sections: { recommendations: { by_symbol: { TEST: { action: 'hold', confidence: 0.8 } } } } },
    })
    const title = await screen.findByRole('heading', { name: '当前信号中性' })
    const card = title.closest<HTMLElement>('[class*="border-2"]')!
    expect(within(card).getByText('原判断')).toBeInTheDocument()
    expect(within(card).getByText('规则信号强度', { exact: false })).toHaveTextContent('50.0%')
    expect(within(card).getByText('判断与报告展示不一致')).toBeInTheDocument()
  })

  it.each([
    ['action', { action: 'sell', confidence: 0.5 }],
    ['confidence', { action: 'hold', confidence: 0.8 }],
  ])('reports a conflict in %s without replacing the nested decision', async (_field, alternate) => {
    openHistory({
      decision: { decisions: { TEST: { symbol: 'TEST', action: 'hold', confidence: 0.5, score: 50 } } },
      report: { sections: { recommendations: { by_symbol: { TEST: alternate } } } },
    })
    expect(await screen.findByRole('heading', { name: '持有' })).toBeInTheDocument()
    expect(screen.getByText('判断与报告展示不一致')).toBeInTheDocument()
  })

  it('keeps an old direction without a score or strength rather than inventing either', async () => {
    openHistory({ decisions: { TEST: { action: 'hold', reasoning: '旧记录只有方向。' } } })
    expect(await screen.findByRole('heading', { name: '持有' })).toBeInTheDocument()
    expect(screen.getByText('规则信号强度', { exact: false })).toHaveTextContent('暂无')
    expect(screen.queryByText('综合评分', { exact: false })).not.toBeInTheDocument()
    expect(screen.getByText('旧记录只有方向。')).toBeInTheDocument()
  })

  it('does not create component scores or prices the old record did not state', async () => {
    openHistory({ decisions: { TEST: {
      action: 'hold', confidence: 0.5, score: 50,
      component_scores: { technical: 0 }, price_targets: { stop_loss: 90 },
    } } })
    expect(await screen.findByText('止损价')).toBeInTheDocument()
    expect(screen.getByText('技术面')).toBeInTheDocument()
    expect(screen.queryByText('基本面')).not.toBeInTheDocument()
    expect(screen.queryByText('当前价格')).not.toBeInTheDocument()
    expect(screen.queryByText('目标价')).not.toBeInTheDocument()
  })

  it('does not report conflict when the nested and displayed decisions agree', async () => {
    openHistory({
      decision: { decisions: { TEST: { symbol: 'TEST', action: 'hold', confidence: 0.5, score: 50 } } },
      report: { sections: { recommendations: { by_symbol: { TEST: displayed } } } },
    })
    expect(await screen.findByRole('heading', { name: '持有' })).toBeInTheDocument()
    expect(screen.queryByText('判断与报告展示不一致')).not.toBeInTheDocument()
  })

  it('fills a missing nested symbol from the next available source', async () => {
    openHistory({
      symbols: ['A', 'B'],
      decision: { decisions: { A: { action: 'buy', confidence: 0.7, score: 70 } }, portfolio_summary: { total_symbols: 2 } },
      decisions: { B: { action: 'hold', confidence: 0.5, score: 50 } },
    })
    const overview = await screen.findByText('全部标的建议')
    const rows = overview.parentElement!
    expect(within(rows).getByText('A')).toBeInTheDocument()
    expect(within(rows).getByText('B')).toBeInTheDocument()
    expect(within(rows).getByText('持有')).toBeInTheDocument()
  })
})
