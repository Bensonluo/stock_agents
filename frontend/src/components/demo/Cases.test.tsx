// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Research from '@/app/demo/research/page'
import Strategy from '@/app/demo/strategy/page'

vi.mock('next/navigation', () => ({ useSearchParams: () => new URLSearchParams('from=watchlist') }))
afterEach(() => vi.unstubAllGlobals())
function click(name: RegExp) {
  fireEvent.click(screen.getByRole('button', { name }))
}

it.each([
  ['28%', '高于预期 0.4'],
  ['30%', '低于预期 1.6'],
  ['32.1%', '低于预期 3.7'],
])('freezes %s and resets without a request', (target, expected) => {
  vi.stubGlobal('fetch', vi.fn())
  render(<Research />)
  expect(screen.queryByText('28.4%')).toBeNull()
  click(new RegExp(target))
  click(/打开三季报/)
  expect(screen.getByRole('heading', { name: new RegExp(expected) })).toBeVisible()
  expect(screen.getByText('≥ ' + target)).toBeVisible()
  click(/只有股价/)
  expect(screen.getByText(/暂时不能判断/)).toBeVisible()
  click(/缺营业成本/)
  expect(screen.getByText(/无法核算毛利率/)).toBeVisible()
  click(/三季报已披露/)
  click(/继续查证/)
  expect(screen.getByText(/本次选择 · 继续查证/)).toBeVisible()
  click(/修改想法/)
  click(/维持标准/)
  expect(screen.getByText(/本次选择 · 维持标准/)).toBeVisible()
  click(/重新体验/)
  expect(screen.queryByText('28.4%')).toBeNull()
  expect(screen.getByRole('link', { name: '返回我的跟踪' })).toHaveAttribute('href', '/watchlist')
  expect(fetch).not.toHaveBeenCalled()
})
it('traces a rejected order to the chosen version and minimum amount', () => {
  vi.stubGlobal('fetch', vi.fn())
  render(<Strategy />)
  click(/V2/)
  click(/比较历史/)
  click(/查看模拟执行/)
  expect(screen.getByText(/少买 100 股/)).toBeVisible()
  click(/¥400/)
  expect(screen.getByText(/可买入 100 股/)).toBeVisible()
  click(/回到方案 V2/)
  expect(fetch).not.toHaveBeenCalled()
})
