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

  it('explains unconfirmed source permission', async () => {
    vi.mocked(API.getStrictDirectionReplay).mockResolvedValue({
      status: 'unavailable', reason: 'source_use_not_confirmed', horizon_bars: 20,
      counts: {}, observations: [],
    })
    render(<StrictDirectionReplay horizon={20} />)
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    expect(await screen.findByText('来源使用未确认。')).toBeInTheDocument()
  })

  it('shows observation provenance and the rank IC limitation', async () => {
    vi.mocked(API.getStrictDirectionReplay).mockResolvedValue({
      status: 'ok', reason: null, horizon_bars: 20, counts: { evaluated: 1 },
      rank_ic: { value: null, reason: 'fewer_than_3_symbols' },
      observations: [{ symbol: 'TEST', action: 'buy', source: 'react',
        formula_version: 'v1', strength: 0.8, entry_date: '2026-11-27',
        exit_date: '2026-12-28', correct: true }],
    })
    render(<StrictDirectionReplay horizon={20} />)
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    expect(await screen.findByText(/来源：react · 公式版本：v1/)).toBeInTheDocument()
    expect(screen.getByText('同一截面不足 3 只有效标的，不计算秩 IC。')).toBeInTheDocument()
  })

  it('lists each refused symbol and the omitted count', async () => {
    vi.mocked(API.getStrictDirectionReplay).mockResolvedValue({
      status: 'unavailable', reason: 'instrument_unverified', horizon_bars: 20, counts: {},
      source_rejections: [
        { symbol: '600000', reason: 'instrument_unverified' },
        { symbol: 'TEST', reason: 'split_inconsistent' },
      ],
      source_rejections_omitted: 2, observations: [],
    })
    render(<StrictDirectionReplay horizon={20} />)
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    expect(await screen.findByText('600000 · 标的或交易所信息未确认。')).toBeInTheDocument()
    expect(screen.getByText('TEST · 拆股与收盘价未能核对一致。')).toBeInTheDocument()
    expect(screen.getByText('另有 2 个标的未列出。')).toBeInTheDocument()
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

  it('separately explains unknown actions and missing strength', async () => {
    vi.mocked(API.getStrictDirectionReplay).mockResolvedValue({
      status: 'ok', reason: null, horizon_bars: 20,
      counts: { evaluated: 1, claims_unknown_action: 2, claims_missing_or_invalid_strength: 1 },
      observations: [],
    })
    render(<StrictDirectionReplay horizon={20} />)
    fireEvent.click(screen.getByRole('button', { name: '检查严格回放' }))
    expect(await screen.findByText('无法识别的动作，已排除 · 2 个判断')).toBeInTheDocument()
    expect(screen.getByText('缺少有效强度（不影响方向评估） · 1 个判断')).toBeInTheDocument()
  })
})
