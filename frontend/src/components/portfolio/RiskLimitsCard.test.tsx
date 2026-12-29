// @vitest-environment jsdom
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { RiskLimitsCard } from './RiskLimitsCard'
import { kindNames, risk } from '@/lib/risk-api'

vi.mock('@/lib/risk-api', () => ({
  kindNames: { confirmed_assumption: '共同业务假设', historical_correlation: '历史相关', user_stress: '人为压力情景' },
  risk: { shared: vi.fn(), limits: vi.fn(), evaluate: vi.fn(), update: vi.fn(), removeLimit: vi.fn() },
}))
const episode = (id: string, recovered_at: string | null) => ({ id, opened_at: '2026-01-01', recovered_at, last_value: '0.4', reminder_item_id: id })
beforeEach(() => {
  vi.mocked(risk.shared).mockResolvedValue({items: [{tag:'x', label:'需求', kind:'confirmed_assumption', total_weight:'0.4', positions:[{symbol:'A', weight:'0.4', theses:[{id:'1',statement:'理由一',watch_item_id:'1'},{id:'2',statement:'理由二',watch_item_id:'2'}]}]}]})
  vi.mocked(risk.limits).mockResolvedValue({items: [{id:'l',metric:'max_single_weight',scope:null,threshold:'0.2',version:1,episodes:[episode('first', null)]}]})
})
it('shows one holding weight and both original statements', async () => {
  render(<RiskLimitsCard portfolioId="p" />)
  expect(await screen.findByText(/需求 · 共同业务假设 · 40/)).toBeTruthy()
  fireEvent.click(screen.getByText('点开查看原话'))
  expect(screen.getByText('理由一')).toBeTruthy()
  expect(screen.getByText('理由二')).toBeTruthy()
  expect(screen.getAllByText(/A · 40/)).toHaveLength(1)
})
it('keeps one reminder across updates and shows another after recovery', async () => {
  render(<RiskLimitsCard portfolioId="p" />)
  await screen.findByText(/提醒 first/)
  vi.mocked(risk.evaluate).mockResolvedValue({items: [{limit_id:'l',value:'0.4',breached:true,stale_prices:[],priced_as_of:'2026-01-01',action:'updated',episode:episode('first',null)}]})
  for (let i = 0; i < 3; i++) { fireEvent.click(screen.getByText('检查上限')); await waitFor(() => expect(risk.evaluate).toHaveBeenCalledTimes(i + 1)) }
  expect(screen.getAllByText(/提醒 first/)).toHaveLength(1)
  vi.mocked(risk.limits).mockResolvedValue({items:[{id:'l',metric:'max_single_weight',scope:null,threshold:'0.2',version:1,episodes:[episode('first','2026-01-02'),episode('second',null)]}]})
  fireEvent.click(screen.getByText('检查上限'))
  expect(await screen.findByText(/提醒 second/)).toBeTruthy()
})

it('focuses the targeted limit, separates edits and reports a removed target', async () => {
  const first={id:'a',metric:'sector_weight',scope:'技术',threshold:'0.4',version:7,episodes:[]}
  const second={id:'b',metric:'max_single_weight',scope:null,threshold:'0.2',version:2,episodes:[{
    ...episode('alert',null),last_value:'0.25',evidence:{threshold:'0.2',positions:[{symbol:'ABC',weight:'0.25'}]},
  }]}
  vi.mocked(risk.limits).mockResolvedValue({items:[first,second]})
  const page=render(<RiskLimitsCard portfolioId="p2" targetLimit="b" />)
  expect(await screen.findByText(/超出 5 个百分点/)).toBeVisible()
  expect(screen.getByText(/涉及持仓：ABC 25%/)).toBeVisible()
  expect(document.activeElement).toHaveTextContent('超出 5 个百分点')
  const fields=screen.getAllByLabelText('调整上限')
  fireEvent.change(fields[1],{target:{value:'0.28'}})
  expect(fields[0]).toHaveValue('0.4')
  expect(screen.getByLabelText('上限（小数）')).toHaveValue('0.2')
  fireEvent.click(screen.getAllByText('保存')[1])
  await waitFor(()=>expect(risk.update).toHaveBeenCalledWith('b','0.28',2))
  vi.mocked(risk.limits).mockResolvedValue({items:[first]})
  page.rerender(<RiskLimitsCard portfolioId="p1" targetLimit="b" />)
  expect(await screen.findByText(/对应上限已删除或不属于此组合/)).toBeVisible()
  expect(screen.getByRole('link',{name:'返回待办'})).toHaveAttribute('href','/inbox')
  expect(screen.getByLabelText('调整上限')).toHaveValue('0.4')
})
