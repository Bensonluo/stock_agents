// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { DeviationTable, DeviationsView } from './DeviationsView'
import { fetchDeviations } from '@/lib/trace-api'

vi.mock('@/lib/trace-api', () => ({ fetchDeviations: vi.fn() }))

it('shows target, holding, reason and pending review', () => {
  render(<DeviationTable rows={[{ symbol: '600000', target_weight: '0.25', allocated_shares: 100, final_shares: 0, status: 'pending_review', reasons: [{ code: 'risk_gate', detail: 'limit' }] }]} />)
  expect(screen.getByText('600000')).toBeTruthy()
  expect(screen.getByText('25.0%')).toBeTruthy()
  expect(screen.getByText(/待排查/)).toBeTruthy()
  expect(screen.getByText(/风控拒绝/)).toBeTruthy()
})

it('reads each reason by name and keeps its detail on a second line', () => {
  render(<DeviationTable rows={[{ symbol: 'AAPL', target_weight: null, allocated_shares: null, final_shares: 66, status: 'explained', reasons: [
    { code: 'no_open_price', detail: 'No execution price supplied' }, { code: 'made_up_code', detail: '' }] }]} />)
  expect(screen.getByText('缺少开盘价')).toBeTruthy()
  // The reason's fixed detail reads in the page's words under its code.
  expect(screen.getByText('当天没有可用的成交价，没有下单。')).toBeTruthy()
  expect(screen.queryByText('No execution price supplied')).toBeNull()
  expect(screen.getByText('made_up_code')).toBeTruthy()
  expect(screen.queryByText(/待排查/)).toBeNull()
})

it('reads the fixed details of lot rounding and the cash buffer, each with its numbers', () => {
  render(<DeviationTable rows={[
    { symbol: 'AAPL', target_weight: '0.03', allocated_shares: null, final_shares: 0, status: 'explained', reasons: [{ code: 'lot_below_min', detail: 'Lot size 100' }] },
    { symbol: 'MSFT', target_weight: '0.2', allocated_shares: 150, final_shares: 100, status: 'explained', reasons: [{ code: 'lot_below_min', detail: 'Rounded to lot size 50' }] },
    { symbol: 'GOOGL', target_weight: '0.05', allocated_shares: null, final_shares: null, status: 'explained', reasons: [{ code: 'cash_short', detail: 'Target cut to 0.02 by the cash buffer 0.05' }] },
    { symbol: 'JNJ', target_weight: '0.06', allocated_shares: 241, final_shares: 241, status: 'explained', reasons: [{ code: 'manual_intervention', detail: 'reb-2026-12-26' }] },
  ]} />)
  expect(screen.getByText('不足一手（每手 100 股），没有下单。')).toBeTruthy()
  expect(screen.getByText('按整手取整，不足一手的零头没有买（每手 50 股）。')).toBeTruthy()
  expect(screen.getByText('为现金缓冲（5.0%）留出资金后，这只股票的目标仓位只到 2.0%。')).toBeTruthy()
  expect(screen.getByText('由这次手动调仓改动：reb-2026-12-26')).toBeTruthy()
})

it('shows a detail it cannot read as the backend stated it', () => {
  render(<DeviationTable rows={[{ symbol: 'AAPL', target_weight: '0.1', allocated_shares: null, final_shares: 10, status: 'explained', reasons: [{ code: 'no_open_price', detail: 'something else' }] }]} />)
  expect(screen.getByText('something else')).toBeTruthy()
})

it('picks a query date or clears it', async () => {
  vi.mocked(fetchDeviations).mockResolvedValue({ deviations: [], pending_review: false })
  render(<DeviationsView accountId="a1" />)
  const picker = within(await screen.findByRole('group', { name: '查询日期' }))
  fireEvent.change(picker.getByLabelText('年'), { target: { value: '2026' } })
  fireEvent.change(picker.getByLabelText('月'), { target: { value: '12' } })
  fireEvent.change(picker.getByLabelText('日'), { target: { value: '25' } })
  await waitFor(() => expect(vi.mocked(fetchDeviations)).toHaveBeenLastCalledWith('a1', '2026-12-25'))
  fireEvent.click(screen.getByRole('button', { name: '清除' }))
  await waitFor(() => expect(vi.mocked(fetchDeviations)).toHaveBeenLastCalledWith('a1', ''))
})

it('reads before it states an empty list', async () => {
  vi.mocked(fetchDeviations).mockResolvedValue({ deviations: [], pending_review: false })
  render(<DeviationsView accountId="a1" />)
  expect(screen.getByRole('status').textContent).toBe('正在读取…')
  await screen.findByText('暂无差异记录')
})

it('states a failed read with its cause and retries', async () => {
  vi.mocked(fetchDeviations).mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue({ deviations: [], pending_review: true })
  render(<DeviationsView accountId="a1" />)
  const alert = await screen.findByRole('alert')
  expect(screen.queryByText('暂无差异记录')).toBeNull()
  fireEvent.click(alert.querySelector('button') as HTMLButtonElement)
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  expect(screen.getByText('待排查：运行记录未完整写入。')).toBeTruthy()
})
