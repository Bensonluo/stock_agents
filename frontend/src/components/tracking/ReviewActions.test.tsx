// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { type ReviewTask } from '@/lib/research-api'
import { ReviewActions } from './ReviewActions'
import { WatchThesisDialog } from './WatchThesisDialog'

const task: ReviewTask = {
  id: 'item-q3', status: 'done', version: 3, check_id: 'check-q3', rule_id: 'rule-1',
  target_period: '2026Q3', value: '0.29999', outcome: 'not_met', kind: 'review', actions: [],
  rule: { metric: 'gross_margin_sq', operator: '>=', threshold: '0.30', version: 1, unit: 'ratio' },
}
const reply = { ok: true, json: async () => ({}) }
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('saves a percentage as one ratio and makes the target period explicit', async () => {
  const fetcher = vi.fn().mockResolvedValue(reply)
  vi.stubGlobal('fetch', fetcher)
  render(<WatchThesisDialog symbol="600000" threadId={null} onClose={() => {}} />)
  fireEvent.change(screen.getByLabelText('观察条件'), {target:{value:'margin-percent'}})
  expect(screen.getByLabelText('目标毛利率（%）')).toHaveValue('30')
  fireEvent.change(screen.getByLabelText('目标报告期'), {target:{value:'2026Q3'}})
  fireEvent.click(screen.getByRole('button', {name:'确认关注'}))
  await screen.findByText(/已保存/)
  expect(JSON.parse(fetcher.mock.calls[0][1].body).rule).toMatchObject({
    metric:'gross_margin_sq', threshold:'0.30', target_period:'2026Q3',
  })
})

it('retains precision below 30% and continues only the selected item', async () => {
  const reload = vi.fn()
  const fetcher = vi.fn().mockResolvedValue(reply)
  vi.stubGlobal('fetch', fetcher)
  render(<ReviewActions task={task} reload={reload} canContinue />)
  fireEvent.click(screen.getByText(/设置下一期 ·/))
  expect(screen.getByText(/实际 29.999%/)).toBeInTheDocument()
  expect(screen.getByLabelText('目标毛利率（%）')).toHaveValue('30')
  fireEvent.change(screen.getByLabelText('下一报告期'),{target:{value:'2026Q4'}})
  fireEvent.change(screen.getByLabelText('目标毛利率（%）'),{target:{value:'29.999'}})
  fireEvent.click(screen.getByRole('button',{name:'设置下一期'}))
  await waitFor(() => expect(reload).toHaveBeenCalledOnce())
  const [url,options] = fetcher.mock.calls[0]
  expect(url).toContain('/inbox/item-q3/resolve')
  expect(JSON.parse(options.body)).toMatchObject({
    action:'next', expected_version:3, new_rule:{threshold:'0.29999',target_period:'2026Q4'},
  })
})

it('does not scale non-ratio readings', () => {
  render(<ReviewActions reload={vi.fn()} task={{...task,status:'open',actions:['maintain'],value:'28',
    rule:{metric:'pe_ratio',threshold:'30',operator:'<=',version:3,unit:'multiple'}}} />)
  expect(screen.getByText(/30 · 实际 28$/)).toBeInTheDocument()
  expect(screen.queryByText(/2800/)).not.toBeInTheDocument()
})
