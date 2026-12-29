// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { plansApi } from '@/lib/plans-api'
import { bindingApi } from '@/lib/binding-api'
import { BindingOriginCard } from '@/components/paper/BindingOriginCard'
import { ArchivePicker } from './ArchivePicker'

afterEach(() => vi.restoreAllMocks())

it('selects a scoped archive by name, version and range', async () => {
  const api = vi.spyOn(plansApi, 'archives').mockResolvedValue({
    items: [{ name: '周调仓实验', version: 2, start: '2025-01-02', end: '2026-01-02', plan_id: 'p1', experiment_id: 'e2' }],
    has_more: false,
  })
  const choose = vi.fn()
  render(<ArchivePicker value="" choose={choose} />)
  fireEvent.change(screen.getByLabelText('按方案名或版本查找归档'), { target: { value: '周调仓实验 V2' } })
  expect(await screen.findByRole('option', { name: /周调仓实验 · V2 · 2025-01-02 至 2026-01-02/ })).toBeTruthy()
  expect(api).toHaveBeenCalledWith('周调仓实验 V2', 0)
  fireEvent.change(screen.getByLabelText('选择已归档的固定实验'), { target: { value: 'e2' } })
  expect(choose).toHaveBeenLastCalledWith('e2')
})

it('links the account to its frozen version and shows first effective day', async () => {
  vi.spyOn(bindingApi, 'origin').mockResolvedValue({
    plan_id: 'p1', plan_name: '周调仓实验', plan_version: 2, first_effective_trading_day: '2026-01-05',
    differences: [{ field: 'min_trade_notional', account_value: 500, plan_value: 0, effect: '最低金额', source: '账户' }],
  })
  render(<BindingOriginCard accountId="paper1" />)
  expect(await screen.findByRole('link', { name: /周调仓实验 V2/ })).toHaveAttribute('href', '/plans/p1?version=2')
  expect(screen.getByText(/2026-01-05/)).toBeTruthy()
  expect(screen.getByText(/最低金额 0 → 500/)).toBeTruthy()
})
