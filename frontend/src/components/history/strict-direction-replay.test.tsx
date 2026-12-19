// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { StrictDirectionReplay } from './StrictDirectionReplay'
import { API } from '@/lib/utils'

vi.mock('@/lib/utils', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/utils')>()
  return { ...actual, API: { getStrictDirectionReplay: vi.fn() } }
})

beforeEach(() => vi.mocked(API.getStrictDirectionReplay).mockReset())

describe('StrictDirectionReplay', () => {
  it('only checks on user request and explains disabled status', async () => {
    vi.mocked(API.getStrictDirectionReplay).mockResolvedValue({
      status: 'disabled', reason: 'feature_disabled', horizon_bars: 20, counts: {}, observations: [],
    })
    render(<StrictDirectionReplay horizon={20} />)
    expect(API.getStrictDirectionReplay).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    expect(await screen.findByText('严格回放尚未启用。')).toBeInTheDocument()
    expect(API.getStrictDirectionReplay).toHaveBeenCalledWith(20)
  })

  it('explains that unverified prices are excluded', async () => {
    vi.mocked(API.getStrictDirectionReplay).mockResolvedValue({
      status: 'unavailable', reason: 'price_or_calendar_unverified', horizon_bars: 20,
      records_examined: 1, counts: { excluded_missing_price_convention: 1 }, observations: [],
    })
    render(<StrictDirectionReplay horizon={20} />)
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    expect(await screen.findByText(/行情复权口径或交易日历尚无法确认/)).toBeInTheDocument()
    expect(screen.getByText('行情复权口径未确认 · 1 个判断')).toBeInTheDocument()
    expect(screen.queryByText(/已评估/)).not.toBeInTheDocument()
  })

  it('does not display an old horizon after changing the selection', async () => {
    let resolve: (value: Awaited<ReturnType<typeof API.getStrictDirectionReplay>>) => void = () => {}
    vi.mocked(API.getStrictDirectionReplay).mockReturnValue(new Promise((r) => { resolve = r }))
    const { rerender } = render(<StrictDirectionReplay horizon={20} />)
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    rerender(<StrictDirectionReplay horizon={5} />)
    resolve({ status: 'ok', reason: null, horizon_bars: 20, counts: { evaluated: 1 }, observations: [] })
    await Promise.resolve()
    expect(screen.queryByText(/已评估 1 个判断/)).not.toBeInTheDocument()
  })
})
