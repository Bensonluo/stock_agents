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

  it('states the reading of the shuffled paths, and nothing when the run stated none', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      monte_carlo: { sims: 1000, max_drawdown_median: 0.12, run_max_drawdown_share: 0.37 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: /打乱顺序模拟/ })
    expect(section.textContent).toContain('Path Max Drawdown12.00%')
    expect(section.textContent).toContain("Paths Drawing This Run's37.00%")
    expect(section.textContent).toContain('Path Ending Return (5th)—')
  })

  it('shows no shuffled-path section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(screen.queryByRole('region', { name: /打乱顺序模拟/ })).not.toBeInTheDocument()
  })

  it('states the shape of the returns, and nothing when the result states none', async () => {
    runBacktest.mockResolvedValue({ ...result, distribution: { cvar_95_daily: -0.012, tail_ratio: 1.4 } })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: 'Distribution' })
    expect(section.textContent).toContain('Daily CVaR 95%-1.20%')
    expect(section.textContent).toContain('Tail Ratio 95/51.40x')
  })

  it('states how firmly the Sharpe ratio is read', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      sharpe_confidence: { sharpe_band: { samples: 1000, p5: -0.4, median: 0.5, p95: 1.2 }, stability: null, sharpe_above_zero_prob: 0.71 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: 'Sharpe Confidence' })
    expect(section.textContent).toContain('Sharpe 95% Band-0.40 – 1.20')
    expect(section.textContent).toContain('Prob. Sharpe > 071.0%')
    expect(section.textContent).toContain('Stability—')
  })

  it('shows no Sharpe confidence section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))
    await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(screen.queryByRole('region', { name: 'Sharpe Confidence' })).not.toBeInTheDocument()
  })

  it('states the drawdown readings of the run', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      drawdown_readings: { longest_underwater_bars: 76, ulcer_index: 0.0225, martin_ratio: null, recovery_factor: 0.2345 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: 'Drawdown Reading' })
    expect(section.textContent).toContain('Longest Underwater76 bars')
    expect(section.textContent).toContain('Ulcer Index2.25%')
    expect(section.textContent).toContain('Martin—')
    expect(section.textContent).toContain('Recovery Factor0.23')
  })

  it('shows no drawdown reading section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(screen.queryByRole('region', { name: 'Drawdown Reading' })).not.toBeInTheDocument()
  })

  it('shows no distribution section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(screen.queryByRole('region', { name: 'Distribution' })).not.toBeInTheDocument()
  })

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

  it('sends the benchmark only when one is named and states the run against it', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      benchmark: { symbol: '^GSPC', unavailable: false, total_return: 0.2, excess: -0.05, beta: 1.1 },
      benchmark_equity: [{ date: '2024-01-01', value: 100 }],
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.change(screen.getByLabelText(/基准代码/), { target: { value: ' ^GSPC ' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: 'vs ^GSPC' })
    expect(section.textContent).toContain('Benchmark Return+20.00%')
    expect(section.textContent).toContain('Excess-5.00%')
    expect(section.textContent).toContain('Beta1.10')
    expect(section.textContent).toContain('Upside Capture—')
    expect(runBacktest.mock.lastCall?.[0].benchmark_symbol).toBe('^GSPC')
    // A benchmark path this short has no whole window of beta to read.
    expect(screen.getByText('与基准共享的 bar 不足 126 根,不画滚动 beta')).toBeInTheDocument()
  })

  it('leaves the benchmark out of the request and the result when none is named', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.change(screen.getByLabelText(/基准代码/), { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: 'Deepest Drawdowns' })
    expect(runBacktest.mock.lastCall?.[0]).not.toHaveProperty('benchmark_symbol')
    expect(screen.queryByText(/^vs /)).toBeNull()
    expect(screen.queryByText(/滚动 beta/)).toBeNull()
  })

  it('says so when the named benchmark has no data', async () => {
    runBacktest.mockResolvedValue({ ...result, benchmark: { symbol: 'SPY', unavailable: true } })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/基准 SPY 没有取到行情/)).toBeInTheDocument()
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

