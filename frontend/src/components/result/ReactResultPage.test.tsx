// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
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

  it('hands the run\'s symbols to the page for the tab title, and states none for an old run', async () => {
    const onSymbols = vi.fn()
    vi.spyOn(API, 'getReactResult').mockResolvedValue({ ...RESULT, symbols: ['600519', 'AAPL'] } as never)
    render(<ReactResultPage threadId="react-1" onSymbols={onSymbols} />)
    await screen.findByTitle('600519、AAPL')
    expect(onSymbols).toHaveBeenCalledWith(['600519', 'AAPL'])
    cleanup()

    const later = vi.fn()
    vi.spyOn(API, 'getReactResult').mockResolvedValue(RESULT as never)
    render(<ReactResultPage threadId="react-old" onSymbols={later} />)
    await screen.findByRole('heading', { name: '智能体研究报告' })
    expect(later).not.toHaveBeenCalled()
  })

  it('keeps an invalid old strength unavailable when opening print', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: { sections: { recommendations: { by_symbol: {
        A: { action: 'buy', confidence: 1.5 },
      } } } },
    } as never)
    render(<ReactResultPage threadId="react-1" />)
    expect(await screen.findByText('规则信号强度 暂无')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '导出 PDF' }))
    expect(print).toHaveBeenCalledOnce()
    expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    expect(screen.queryByText('规则信号强度 150%')).not.toBeInTheDocument()
  })

  it('prints the visible unavailable decision without showing a placeholder strength', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: { sections: { recommendations: { by_symbol: {
        A: { action: 'hold', decision_status: 'insufficient_data', confidence: null },
      } } } },
    } as never)
    render(<ReactResultPage threadId="react-1" />)
    expect(await screen.findByText('暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    const button = screen.getByRole('button', { name: '导出 PDF' })
    expect(button).toHaveClass('no-print')
    fireEvent.click(button)
    expect(print).toHaveBeenCalledOnce()
    expect(screen.queryByText('规则信号强度 50%')).not.toBeInTheDocument()
  })

  it.each([
    ['no quotes', 'insufficient_data', null, '暂无法判断', '规则信号强度 暂无'],
    ['empty analysis', 'insufficient_data', null, '暂无法判断', '规则信号强度 暂无'],
    ['neutral hold', 'assessed', 0.5, '当前信号中性', '规则信号强度 50%'],
    ['risk limited', 'risk_limited', 0.5, '风险限制，暂不增加暴露', '规则信号强度 50%'],
    ['real zero', 'assessed', 0, '当前信号中性', '规则信号强度 0%'],
    ['missing strength', 'assessed', null, '当前信号中性', '规则信号强度 暂无'],
  ])('shows %s and copies the original answer, not a fabricated report', async (state, status, confidence, label, strength) => {
    const copy = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText: copy } })
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      answer: `合成样例：${state}`,
      report: { sections: {
        recommendations: { by_symbol: { A: { action: 'hold', decision_status: status, confidence } } },
        ...(state === 'no quotes' ? { technical_analysis: { by_symbol: { A: { status: 'insufficient_data' } } } } : {}),
      } },
    } as never)
    render(<ReactResultPage threadId="react-sample" />)
    expect(await screen.findByText(label)).toBeInTheDocument()
    expect(screen.getByText(strength)).toBeInTheDocument()
    if (state === 'no quotes') expect(screen.getByText(/行情数据不可用/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '复制 Markdown' }))
    expect(copy).toHaveBeenCalledWith(`合成样例：${state}`)
    vi.unstubAllGlobals()
  })

  it.each([-1, 101, true, Number.NaN, Number.POSITIVE_INFINITY])(
    'does not show invalid stored composite score %s as a number or bar',
    async (score) => {
      vi.spyOn(API, 'getReactResult').mockResolvedValue({
        ...RESULT,
        report: { sections: { recommendations: { by_symbol: {
          A: { action: 'hold', decision_status: 'assessed', confidence: 0.5, composite_score: score },
        } } } },
      } as never)
      render(<ReactResultPage threadId="react-old" />)
      const label = await screen.findByText('综合评分')
      expect(label.parentElement).toHaveTextContent('暂无')
      expect(label.parentElement?.parentElement?.querySelector('[role="progressbar"]')).toBeNull()
    },
  )

  it.each(['insufficient_data', 'unavailable'])(
    'shows no overall technical verdict when the block is %s',
    async (status) => {
      vi.spyOn(API, 'getReactResult').mockResolvedValue({
        ...RESULT,
        report: { sections: { technical_analysis: {
          overall_outlook: 'neutral', by_symbol: { A: { status } },
        } } },
      } as never)
      render(<ReactResultPage threadId="react-empty" />)
      const outlook = await screen.findByText('整体展望')
      expect(outlook.parentElement).toHaveTextContent('整体展望暂无')
      expect(screen.getByText(/行情数据不可用/)).toBeInTheDocument()
      expect(screen.queryByText('中性')).not.toBeInTheDocument()
    },
  )

  it('shows unavailable quote and fundamental fields without placeholder values', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: { sections: {
        overview: { market_summary: { A: { current_price: null, change_percent: null, sector: null, market_cap: null } } },
        fundamental_analysis: { overall_rating: 'insufficient_data', by_symbol: { A: { overall_score: null, recommendation: null } } },
      } },
    } as never)
    render(<ReactResultPage threadId="react-empty" />)
    expect(await screen.findByText('市场概览')).toBeInTheDocument()
    expect(screen.getAllByText('暂无').length).toBeGreaterThanOrEqual(6)
    expect(screen.queryByText('持有')).not.toBeInTheDocument()
    expect(screen.queryByText('- / 100')).not.toBeInTheDocument()
  })

  it('shows missing sentiment and risk without neutral or zero placeholders', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: { sections: {
        sentiment_analysis: { overall: { sentiment: 'neutral', score: 0, articles_analyzed: 0 },
          by_symbol: { A: { sentiment: 'neutral', score: 0, article_count: 0, trend: 'stable' } } },
        risk_analysis: { overall_risk: 'insufficient_data',
          by_symbol: { A: { risk_level: 'insufficient_data', risk_score: null } } },
      } },
    } as never)
    render(<ReactResultPage threadId="react-missing" />)
    expect(await screen.findByText('情绪分析')).toBeInTheDocument()
    expect(screen.queryByText('中性')).not.toBeInTheDocument()
    expect(screen.queryByText('风险分')).not.toBeInTheDocument()
    expect(screen.queryByText('得分')).not.toBeInTheDocument()
    expect(screen.getAllByText('暂无').length).toBeGreaterThanOrEqual(4)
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

  it('reads the technical block a symbol carries in the words the pipeline page uses', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: {
        sections: {
          technical_analysis: {
            overall_outlook: 'bullish',
            by_symbol: {
              AAPL: {
                trend: 'strong_bearish', trend_strength: 'very_strong', adx: 31.2, rsi: 'overbought', macd: 'bearish',
                weekly_trend: {
                  status: 'available',
                  alignment: { state: 'mixed', weeks_in_state: 3 },
                  recent_crosses: { '5_vs_10': { direction: 'death', weeks_since: 0 } },
                },
              },
            },
          },
          fundamental_analysis: { overall_rating: 'hold', by_symbol: { AAPL: { recommendation: 'reduce' } } },
        },
      },
    } as never)
    render(<ReactResultPage threadId="react-1" />)
    expect(await screen.findByText('走势很强')).toBeInTheDocument()
    expect(screen.getByText(/ADX 31\.2/)).toBeInTheDocument()
    expect(screen.getByText('强势看跌')).toBeInTheDocument()
    expect(screen.getByText('看跌')).toBeInTheDocument()
    expect(screen.getByText('超买')).toBeInTheDocument()
    expect(screen.queryByText('极强')).not.toBeInTheDocument()
    expect(screen.getByText('5 / 10 周线交叉')).toBeInTheDocument()
    expect(screen.queryByText('交叉 5/vs_10')).not.toBeInTheDocument()
    expect(screen.getByText('持有')).toBeInTheDocument()
    expect(screen.getByText('减仓')).toBeInTheDocument()
    expect(screen.queryByText(/^中性$/)).not.toBeInTheDocument()
    expect(screen.queryByText(/very_strong|strong_bearish|overbought/)).not.toBeInTheDocument()
  })

  it('shows the four scores behind a symbol\'s fundamental score', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: {
        sections: {
          fundamental_analysis: {
            overall_rating: 'hold',
            by_symbol: {
              AAPL: {
                recommendation: 'hold',
                overall_score: { score: 52 },
                profitability: 'excellent',
                profitability_score: 71,
                valuation: 'very_poor',
                valuation_score: 30,
                financial_health: 'good',
                financial_health_score: 66,
                growth: { score: 41, rating: 'neutral' },
                quality: { status: 'available', revenue_cagr: 0.077, cfo_to_net_income: 1.0978, red_flags: [] },
              },
            },
          },
        },
      },
    } as never)
    render(<ReactResultPage threadId="react-1" />)
    const card = (await screen.findByRole('list', { name: '评分构成' })).closest('div')!.parentElement as HTMLElement
    expect(within(card).getByText('盈利能力')).toBeInTheDocument()
    expect(within(card).getByText('估值')).toBeInTheDocument()
    expect(within(card).getByText('财务健康')).toBeInTheDocument()
    expect(within(card).getByText('成长')).toBeInTheDocument()
    expect(within(card).getByText('71 / 100')).toBeInTheDocument()
    expect(within(card).getByText('30 / 100')).toBeInTheDocument()
    expect(within(card).getByText('66 / 100')).toBeInTheDocument()
    expect(within(card).getByText('41 / 100')).toBeInTheDocument()
    expect(within(card).queryByText(/strong|weak|neutral/)).not.toBeInTheDocument()
    expect(within(card).getByText('报表质量')).toBeInTheDocument()
    expect(within(card).getByText('营收复合增速')).toBeInTheDocument()
    expect(within(card).getByText('7.7%')).toBeInTheDocument()
    expect(within(card).getByText('经营现金流 / 净利润')).toBeInTheDocument()
    expect(within(card).getByText('1.10')).toBeInTheDocument()
    expect(within(card).getByText('四项之中，盈利能力得分较高（71 / 100），估值得分较低（30 / 100）。')).toBeInTheDocument()
  })

  it('states where the price sits among the valuation cases under the scenarios', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: {
        sections: {
          fundamental_analysis: {
            overall_rating: 'hold',
            by_symbol: {
              AAPL: {
                recommendation: 'hold',
                valuation_scenarios: {
                  status: 'available',
                  scenarios: { bear: { m: { value: 71.0, upside_pct: -29.0 } }, base: { m: { value: 103.2, upside_pct: 3.2 } }, bull: { m: { value: 123.5, upside_pct: 23.5 } } },
                },
                priced_in: { status: 'available', nearest: 'base', reading: '现价落在三种情形之间，最接近基准情形(距基准 +3.2%)。' },
              },
            },
          },
        },
      },
    } as never)
    render(<ReactResultPage threadId="react-1" />)
    expect(await screen.findByText('现价落在三种情形之间，最接近基准情形(距基准 +3.2%)。')).toBeInTheDocument()
  })

  it('says when a symbol\'s statement quality could not be read for lack of data', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      report: {
        sections: {
          fundamental_analysis: {
            overall_rating: 'buy',
            by_symbol: { '600519': { recommendation: 'buy', quality: { status: 'insufficient_data' } } },
          },
        },
      },
    } as never)
    render(<ReactResultPage threadId="react-1" />)
    expect(await screen.findByText('报表质量：数据不足，未读出')).toBeInTheDocument()
  })

  it('says under the title what was asked, not the id of the run', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue({
      ...RESULT,
      query: '当前估值处于什么区间',
      symbols: ['AAPL', '600519'],
    } as never)
    render(<ReactResultPage threadId="react-0123456789abcdef" />)

    expect(await screen.findByText('AAPL、600519 · 当前估值处于什么区间')).toBeInTheDocument()
    expect(screen.queryByText(/react-0123456789/)).not.toBeInTheDocument()
  })

  it('titles the page for a reader, not by the architecture that wrote it', async () => {
    vi.spyOn(API, 'getReactResult').mockResolvedValue(RESULT as never)
    render(<ReactResultPage threadId="react-1" />)
    const headings = await screen.findAllByRole('heading')
    expect(headings.filter((node) => node.tagName === 'H1').map((node) => node.textContent)).toEqual(['智能体研究报告'])
    // A markdown answer heading of level 1 sits under the page title, as level 2.
    expect(headings.map((node) => node.tagName)).toContain('H2')
  })
})
