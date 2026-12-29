// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ReportBrief, RunState } from './ReportBrief'
import { type Reading, type Evidence, quoteCurrency, quotePrice } from './report-reading'
import { runHref } from '@/lib/result-mode'

vi.mock('@/components/tracking/ReportComparison', () => ({ ReportComparison: () => null }))

const item = (metric: string, value: number): Evidence => ({
  ref: '600519.fundamental.' + metric + '.2026-10-28', metric, value, unit:'ratio',
  as_of:'2026-10-28', source:'fixture', source_ref:'snapshot-' + metric, basis:'single-quarter',
  scope:'consolidated', quality:'verified', period:'2026Q3', formula_version:'sample-v1',
})
const view: Reading = {
  thread_id:'react-fixture', version:'test', query:'有什么风险', symbols:['600519'], status:'completed',
  source:'react', formula_version:'sample-v1', observed_at:'2026-10-31',
  by_symbol: { '600519': {
    market:'cn', currency:'CNY', price:1472.36, as_of:'2026-10-30', available:true,
    audit:'unknown', decision_status:'assessed', action:'buy', strength:0.72, gaps:[],
    evidence:[item('debt_ratio',0.42),item('revenue_growth',0.08)], counter:null, condition:null,
  }},
}

afterEach(() => {cleanup(); vi.unstubAllGlobals()})

describe('归档研究首答', () => {
  it.each(['主要风险', '收入增长', '估值', 'What are the risks?'])('withholds blocked answers for %s', query => {
    const blocked: Reading = { ...view, query, by_symbol: { '600519': { ...view.by_symbol['600519'], audit: 'blocked' } } }
    render(<ReportBrief view={blocked} onWatch={vi.fn()} />)
    expect(screen.getByText(/暂无法判断|No assessment is available/)).toBeInTheDocument()
    expect(screen.queryByText(/负债率 · 42%|收入增速 · 8%|估值对盈利/)).not.toBeInTheDocument()
  })
  it('uses the question to choose valid references and discloses missing valuation assumptions', () => {
    const props = {view,onWatch:vi.fn()}
    const page=render(<ReportBrief {...props} />)
    expect(screen.getByText(/需关注负债压力/)).toBeInTheDocument()
    expect(screen.getByText(/证据审计 未核验/)).toBeInTheDocument()
    expect(screen.getByText(/¥1472.36/)).toBeInTheDocument()
    expect(screen.getByText(/负债率 · 42%/)).toBeInTheDocument()
    expect(screen.queryByText(/snapshot-revenue/)).not.toBeInTheDocument()
    page.rerender(<ReportBrief {...props} view={{...view,query:'增长来源是什么'}} />)
    expect(screen.getByText(/收入增加/)).toHaveTextContent('提价与销量')
    expect(screen.getByText(/收入增速 · 8%/)).toBeInTheDocument()
    page.rerender(<ReportBrief {...props} view={{...view,query:'估值是否合理'}} />)
    expect(screen.getByText(/缺少可核验的估值区间/)).toBeInTheDocument()
    expect(screen.getByText('在案例中试跟踪')).toHaveAttribute('href','/demo/research')
  })
  it('keeps the current symbol and conversation bound across two questions', async () => {
    vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) })
    const fetcher=vi.fn().mockResolvedValueOnce(Response.json({question:'毛利率',turn:1,conversation_id:'c1',answer:'已核对',status:'verified',refs:[]}))
      .mockResolvedValueOnce(Response.json({question:'目标',turn:2,conversation_id:'c1',answer:'待选择目标',status:'target_unknown',refs:[]}))
    vi.stubGlobal('fetch',fetcher)
    render(<ReportBrief view={view} onWatch={vi.fn()} />)
    fireEvent.click(screen.getByText(/继续追问/))
    for (const [question, expected] of [['毛利率','已核对'],['目标','待选择目标']]) {
      fireEvent.change(screen.getByLabelText('追问 600519'),{target:{value:question}})
      fireEvent.click(screen.getByText('发送追问'))
      expect(await screen.findByText(expected)).toBeInTheDocument()
    }
    const ids = fetcher.mock.calls.map(call => JSON.parse(call[1].body).request_id)
    expect(ids[0]).toMatch(/^[a-f0-9]{32}$/)
    expect(ids[0]).not.toBe(ids[1])
    expect(JSON.parse(fetcher.mock.calls[1][1].body)).toMatchObject({turn:1,conversation_id:'c1',symbol:'600519',version:'test'})
    expect(fetcher.mock.calls.map(call=>call[0])).toEqual([expect.stringContaining('/follow-ups'),expect.stringContaining('/follow-ups')])
  })
  it('keeps a failed question and never treats unknown or failed tasks as completed', () => {
    render(<RunState threadId="react-1" status="failed" symbols={['00700','600519']} query="风险" reason="运行超时" />)
    expect(screen.getByRole('alert')).toHaveTextContent('运行超时')
    const params = new URL(screen.getByRole('link').getAttribute('href')!, 'http://local').searchParams
    expect(params.get('symbols')).toBe('00700,600519')
    expect(params.get('q')).toBe('风险')
    expect(screen.queryByText('已完成')).not.toBeInTheDocument()
    for (const status of ['processing','running','pending']) expect(runHref({status,thread_id:'react-1'})).toContain('/monitoring?')
    for (const status of ['unknown','timeout','failed','partial']) expect(runHref({status,thread_id:'react-1'})).toContain('/result?')
  })
  it('will not attach a guessed dollar sign to a conflicting quote', () => {
    expect(quotePrice(0,quoteCurrency('00700'))).toBe('HK$0.00')
    expect(quotePrice(1472.36,quoteCurrency('600519','USD'))).toContain('币种未确认')
    expect(quotePrice(0,quoteCurrency('???'))).toContain('币种未确认')
    expect(quotePrice(null,'CNY')).toBe('暂无')
  })
})
