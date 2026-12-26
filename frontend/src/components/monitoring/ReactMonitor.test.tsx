// @vitest-environment jsdom
import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API } from '@/lib/utils'
import { ReactMonitor } from './ReactMonitor'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const NAMES = { analyze_technical: '技术分析', generate_report: '生成报告' }
const PROGRESS = {
  thread_id: 'react-1',
  status: 'processing',
  iteration: 1,
  max_iterations: 15,
  tools_used: ['analyze_technical', 'generate_report'],
  tool_names_zh: NAMES,
  tool_call_history: [
    { tool: 'analyze_technical', args: { symbol: 'NVDA' }, status: 'ok' },
    { tool: 'unlisted_tool', args: {}, status: 'error' },
  ],
  current_step: 'executing_tools',
  started_at: '2026-12-19T10:00:00+08:00',
  completed_at: null,
}

// The card component states no hook of its own, so a card is found by the title it holds.
function cardHolding(title: HTMLElement): HTMLElement {
  let node: HTMLElement | null = title
  while (node && !node.textContent?.includes('已使用工具')) node = node.parentElement
  if (!node) throw new Error('no card holds the tool badge')
  return node
}

describe('ReactMonitor', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('names the tools used and each call of the timeline in Chinese, keeping an unnamed key', async () => {
    vi.spyOn(API, 'getReactProgress').mockResolvedValue(PROGRESS as never)
    render(<ReactMonitor threadId="react-1" />)
    const badges = await screen.findAllByText('技术分析')
    expect(badges).toHaveLength(2)
    // The timeline comes before the summary, so the summary's badge comes last.
    const used = cardHolding(badges[1])
    expect(within(cardHolding(badges[0])).getByText('unlisted_tool')).toBeInTheDocument()
    expect(within(used).getByText('技术分析')).toBeInTheDocument()
    expect(within(used).getByText('生成报告')).toBeInTheDocument()
    expect(within(used).queryByText('analyze_technical')).not.toBeInTheDocument()
    expect(screen.getByText('unlisted_tool')).toBeInTheDocument()
  })

  it('titles the page for a reader, not by the architecture that runs it', async () => {
    render(<ReactMonitor threadId="react-1" />)
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('智能体研究监控')
  })

  it('states what the run was asked for in place of its id, and the id without it', async () => {
    vi.spyOn(API, 'getReactProgress').mockResolvedValue({
      ...PROGRESS,
      symbols: ['600519', 'AAPL'],
      query: '当前估值处于什么区间',
    } as never)
    render(<ReactMonitor threadId="react-1" />)
    const asked = await screen.findByText('600519、AAPL · 当前估值处于什么区间')
    expect(asked.getAttribute('title')).toBe('600519、AAPL · 当前估值处于什么区间')
    expect(screen.queryByText(/线程/)).not.toBeInTheDocument()
  })

  it('keeps the id when a run states nothing it was asked for', async () => {
    vi.spyOn(API, 'getReactProgress').mockResolvedValue(PROGRESS as never)
    render(<ReactMonitor threadId="react-1" />)
    expect(await screen.findByText('线程 react-1...')).toBeInTheDocument()
  })
})
