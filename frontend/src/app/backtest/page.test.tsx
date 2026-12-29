// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import BacktestPage from './page'

vi.mock('next/navigation', () => ({ useSearchParams: () => new URLSearchParams('symbol=00700') }))
vi.mock('@/lib/utils', async (original) => {
  const actual = await original<typeof import('@/lib/utils')>()
  return { ...actual, API: { ...actual.API, getStrategies: vi.fn().mockResolvedValue({ strategies: [] }) } }
})

it('preserves a holding code with leading zeros across all three forms', async () => {
  render(<BacktestPage />)
  for (const name of ['单次回测', '滚动选参', '信号校准']) {
    fireEvent.mouseDown(screen.getByRole('tab', { name }), { button: 0 })
    expect(await screen.findByLabelText('股票代码')).toHaveValue('00700')
  }
})
