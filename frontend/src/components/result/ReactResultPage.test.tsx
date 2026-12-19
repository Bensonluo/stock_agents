// @vitest-environment jsdom
import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API } from '@/lib/utils'
import { ReactResultPage } from './ReactResultPage'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const RESULT = {
  answer: '# 报告',
  report: null,
  iterations: 2,
  tools_used: ['fetch_stock_data_tool', 'generate_report', 'unlisted_tool'],
  tool_names_zh: { fetch_stock_data_tool: '获取行情数据', generate_report: '生成报告' },
  cost: 0,
}

// The card component states no hook of its own, so a card is found by the title it holds.
function cardHolding(title: HTMLElement): HTMLElement {
  let node: HTMLElement | null = title
  while (node && !node.textContent?.includes('已调用工具')) node = node.parentElement
  if (!node) throw new Error('no card holds the tool badge')
  return node
}

describe('ReactResultPage', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('names each tool it called in Chinese and keeps the key of one the result names only so', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue(RESULT as never)
    render(<ReactResultPage threadId="react-1" />)
    const card = cardHolding(await screen.findByText('获取行情数据'))
    const tools = within(card)
    expect(tools.getByText('生成报告')).toBeInTheDocument()
    expect(tools.getByText('unlisted_tool')).toBeInTheDocument()
    expect(tools.queryByText('fetch_stock_data_tool')).not.toBeInTheDocument()
  })
})
