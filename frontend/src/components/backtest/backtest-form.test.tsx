// @vitest-environment jsdom
// Component-level lock for the input-validation wiring (iterations 136-139):
// a cleared numeric field must block submit with the form's field-named
// Chinese error instead of sending NaN (rendered as null on the wire and
// answered by pydantic's English 422); a cleared symbol must likewise be
// caught client-side instead of shipping ""; a cleared date field must be
// caught before the empty string reaches the wire (iteration 139).
//
// Mock convention (established in signal-quality-card.test.tsx): @/lib/utils
// is a dual-purpose module (API client + shadcn cn()) — an integral module
// mock starves Card/Select/Button of cn before the first assertion, so we
// partially mock: spread the actual module and override only the API
// methods this form calls.
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

// vi.mock factories are hoisted above every const — the shared spy must be
// created hoisted too or the factory reads it before initialization.
const runBacktest = vi.hoisted(() => vi.fn())

vi.mock('@/lib/utils', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/utils')>()
  return {
    ...actual,
    API: {
      ...actual.API,
      getStrategies: vi.fn().mockResolvedValue({ strategies: [] }),
      runBacktest,
    },
  }
})

import { BacktestForm } from './BacktestForm'

describe('BacktestForm input validation (iterations 136-137)', () => {
  it('blocks submit when initial cash is cleared — field-named error, no API call', async () => {
    render(<BacktestForm />)

    const cash = await screen.findByLabelText(/初始资金/)
    fireEvent.change(cash, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/初始资金 无效/)).toBeInTheDocument()
    expect(runBacktest).not.toHaveBeenCalled()
  })

  it('blocks submit when the symbol is cleared — named error, no API call', async () => {
    render(<BacktestForm />)

    const symbol = await screen.findByLabelText(/股票代码/)
    fireEvent.change(symbol, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/股票代码 不能为空/)).toBeInTheDocument()
    expect(runBacktest).not.toHaveBeenCalled()
  })

  it('blocks submit when a date is cleared — named error, no API call', async () => {
    render(<BacktestForm />)

    const start = await screen.findByLabelText(/开始日期/)
    fireEvent.change(start, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/开始日期 无效/)).toBeInTheDocument()
    expect(runBacktest).not.toHaveBeenCalled()
  })

  it('blocks submit when the range is reversed — cross-field error, no API call', async () => {
    render(<BacktestForm />)

    // Defaults are start 2023-01-01 / end 2024-01-01; moving start past end
    // mirrors the backend's end <= start rejection before the wire.
    const start = await screen.findByLabelText(/开始日期/)
    fireEvent.change(start, { target: { value: '2024-06-15' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/日期区间无效——结束日期必须晚于开始日期/)).toBeInTheDocument()
    expect(runBacktest).not.toHaveBeenCalled()
  })

  it('blocks submit when sma_short >= sma_long — strategy constraint, no API call', async () => {
    render(<BacktestForm />)

    // Default strategy is sma_crossover (short 20 / long 50); flipping the
    // short period past the long one mirrors the backend's sma_short >=
    // sma_long rejection before the wire.
    const short = await screen.findByLabelText(/短周期/)
    fireEvent.change(short, { target: { value: '50' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/参数 sma_short 必须小于 sma_long/)).toBeInTheDocument()
    expect(runBacktest).not.toHaveBeenCalled()
  })
})


describe('BacktestForm result', () => {
  const result = {
    symbol: 'AAPL',
    strategy: 'buy_and_hold',
    period: { start: '2024-01-01', end: '2025-12-31' },
    initial_cash: 10000,
    final_value: 10400,
    total_return: 400,
    total_return_pct: 4,
    annual_return: 2,
    sharpe_ratio: 1,
    max_drawdown: 7.2,
    win_rate: 50,
    total_trades: 2,
    equity: [{ date: '2024-01-01', value: 10000 }],
    null_benchmark: null,
    execution_time: 0.1,
    drawdown_episodes: [
      {
        peak_date: '2024-06-03',
        trough_date: '2024-08-23',
        recovery_date: null,
        depth: 0.072,
        bars_to_trough: 58,
        bars_to_recover: null,
      },
    ],
  }

  it('lists the deepest drawdowns of the run', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const table = await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(table.querySelector('tbody')?.textContent).toBe(
      '2024-06-032024-08-23not yet7.20%58not yet',
    )
  })

  it('states the trade distribution of the run', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      trade_stats: { won_trades: 1, lost_trades: 1, avg_trade: 200, buy_hold_return: 0.03 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const table = await screen.findByRole('table', { name: 'TradeStats' })
    expect(table.textContent).toContain('平均每笔盈亏+$200.00')
    expect(table.textContent).toContain('买入持有收益+3.00%')
  })

  it('shows no trade analysis when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(screen.queryByRole('table', { name: 'TradeStats' })).toBeNull()
  })

  it('lists the round trips the run made', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      total_trades: 2,
      trades: [
        { action: 'buy', date: '2024-07-26 00:00:00', price: 79.11, cost: 1 },
        { action: 'sell', date: '2025-07-11 00:00:00', price: 130.63, cost: 1, pnl: 6488.94 },
      ],
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const table = await screen.findByRole('table', { name: 'Trades' })
    expect(table.querySelector('caption')?.textContent).toContain('Trades · 1 round trip')
    expect(table.querySelector('tbody')?.textContent).toBe(
      '2024-07-262025-07-1179.11130.63—+6,488.94————',
    )
  })

  it('lists none when the result carries none', async () => {
    runBacktest.mockResolvedValue({ ...result, drawdown_episodes: undefined })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByText('回测结果')
    expect(screen.queryByRole('table', { name: 'Deepest Drawdowns' })).not.toBeInTheDocument()
  })
})

