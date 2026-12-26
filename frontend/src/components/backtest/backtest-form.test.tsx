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
import { fireEvent, render, screen, within } from '@testing-library/react'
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

describe('BacktestForm opening state', () => {
  it('opens with no stock picked and a range ending today', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 26))
    try {
      render(<BacktestForm />)
      expect(await screen.findByLabelText('股票代码')).toHaveValue('')
      const end = within(screen.getByRole('group', { name: '结束日期' }))
      expect(end.getByLabelText('年')).toHaveValue('2026')
      expect(end.getByLabelText('月')).toHaveValue('12')
      expect(end.getByLabelText('日')).toHaveValue('26')
      const start = within(screen.getByRole('group', { name: '开始日期' }))
      expect(start.getByLabelText('年')).toHaveValue('2025')
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('BacktestForm field hints', () => {
  it('states the unit and the range under each period field', async () => {
    render(<BacktestForm />)

    const short = await screen.findByLabelText('短周期')
    const long = screen.getByLabelText('长周期')
    expect(document.getElementById(short.getAttribute('aria-describedby') ?? '')).toHaveTextContent('K 线平均（5–100）')
    expect(document.getElementById(long.getAttribute('aria-describedby') ?? '')).toHaveTextContent('K 线平均（10–200）')
  })
})

describe('BacktestForm input validation (iterations 136-137)', () => {
  it('blocks submit when initial cash is cleared — field-named error, no API call', async () => {
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })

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

  it('reads each date as year, month and day lists that always hold a whole date', async () => {
    render(<BacktestForm />)

    const start = within(await screen.findByRole('group', { name: '开始日期' }))
    for (const select of [start.getByLabelText('年'), start.getByLabelText('月'), start.getByLabelText('日')]) {
      expect(select).toHaveProperty('value', expect.stringMatching(/^\d+$/))
      expect(within(select).queryByRole('option', { name: '—' })).not.toBeInTheDocument()
    }
    // The end date is as necessary as the start, and a historical range offers no year ahead.
    const end = within(screen.getByRole('group', { name: '结束日期' }))
    for (const select of [end.getByLabelText('年'), end.getByLabelText('月'), end.getByLabelText('日')]) {
      expect(within(select).queryByRole('option', { name: '—' })).not.toBeInTheDocument()
    }
    expect(within(end.getByLabelText('年')).queryByRole('option', { name: `${new Date().getFullYear() + 1} 年` })).not.toBeInTheDocument()
  })

  it('blocks submit when the range is reversed — cross-field error, no API call', async () => {
    render(<BacktestForm />)

    // The form opens on a range ending today; moving the end before the start
    // mirrors the backend's end <= start rejection before the wire.
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    const end = within(await screen.findByRole('group', { name: '结束日期' }))
    fireEvent.change(end.getByLabelText('年'), { target: { value: '2020' } })
    fireEvent.change(end.getByLabelText('月'), { target: { value: '01' } })
    fireEvent.change(end.getByLabelText('日'), { target: { value: '01' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText(/日期区间无效——结束日期必须晚于开始日期/)).toBeInTheDocument()
    expect(runBacktest).not.toHaveBeenCalled()
  })

  it('blocks submit when sma_short >= sma_long — strategy constraint, no API call', async () => {
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })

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


describe('BacktestForm range presets', () => {
  it('fills both dates with a span ending today', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 26))
    try {
      render(<BacktestForm />)
      fireEvent.click(await screen.findByRole('button', { name: '近 3 年' }))
      const start = within(screen.getByRole('group', { name: '开始日期' }))
      const end = within(screen.getByRole('group', { name: '结束日期' }))
      expect(start.getByLabelText('年')).toHaveValue('2023')
      expect(start.getByLabelText('月')).toHaveValue('12')
      expect(start.getByLabelText('日')).toHaveValue('26')
      expect(end.getByLabelText('年')).toHaveValue('2026')
      expect(end.getByLabelText('日')).toHaveValue('26')
    } finally {
      vi.useRealTimers()
    }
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
    expect(section.textContent).toContain('路径最大回撤(中位数)12.00%')
    expect(section.textContent).toContain("回撤不小于本次的路径占比37.00%")
    expect(section.textContent).toContain('路径期末收益(5 分位)—')
  })

  it('shows no shuffled-path section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('region', { name: /打乱顺序模拟/ })).not.toBeInTheDocument()
  })

  it('states the shape of the returns, and nothing when the result states none', async () => {
    runBacktest.mockResolvedValue({ ...result, distribution: { cvar_95_daily: -0.012, tail_ratio: 1.4, var_95_daily: -0.006 } })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: '收益分布' })
    expect(section.textContent).toContain('VaR 95%(日度)-0.60%')
    expect(section.textContent).toContain('CVaR 95%(日度)-1.20%')
    expect(section.textContent).toContain('尾部比率 95/51.40x')
  })

  it('states how firmly the Sharpe ratio is read', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      sharpe_confidence: { sharpe_band: { samples: 1000, p5: -0.4, median: 0.5, p95: 1.2 }, stability: null, sharpe_above_zero_prob: 0.71, skew: -0.3, kurtosis: 2.1 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: '夏普比率的把握' })
    expect(section.textContent).toContain('夏普 95% 区间-0.40 – 1.20')
    expect(section.textContent).toContain('夏普高于零的概率71.0%')
    expect(section.textContent).toContain('曲线稳定性—')
    expect(section.textContent).toContain('偏度-0.30')
    expect(section.textContent).toContain('超额峰度2.10')
  })

  it('shows no Sharpe confidence section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))
    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('region', { name: '夏普比率的把握' })).not.toBeInTheDocument()
  })

  it('states the winning periods and the best and worst periods of the run', async () => {
    const month = { wins: 14, periods: 23, benchmark: { wins: 12, periods: 23 } }
    runBacktest.mockResolvedValue({
      ...result,
      win_periods: { M: month },
      period_extremes: { M: { best: 0.028, best_period: '2025-01', worst: -0.0485, worst_period: '2025-02', benchmark: null } },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const win = await screen.findByRole('table', { name: '各周期赚钱占比' })
    expect(within(win).getAllByRole('row')[1].textContent).toBe('月60.9% (14 / 23)52.2% (12 / 23)')
    const extremes = screen.getByRole('table', { name: '各周期最好与最差收益' })
    expect(within(extremes).getAllByRole('row')[1].textContent).toBe('月+2.80% (2025-01)-4.85% (2025-02)')
  })

  it('shows no period tables when the result carries none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))
    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('table', { name: '各周期赚钱占比' })).not.toBeInTheDocument()
    expect(screen.queryByRole('table', { name: '各周期最好与最差收益' })).not.toBeInTheDocument()
  })

  it('states the risk-adjusted readings of the run', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      risk_adjusted_readings: { autocorr_penalty: 1.05, smart_sharpe: 0.84, smart_sortino: 1.1, omega_ratio: 1.37, kelly_fraction: 0.37, common_sense_ratio: 1.86 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: '风险调整读数' })
    expect(section.textContent).toContain('自相关惩罚1.05x')
    expect(section.textContent).toContain('自相关调整后夏普0.84')
    expect(section.textContent).toContain('自相关调整后索提诺1.10')
    expect(section.textContent).toContain('Omega 比率1.37x')
    expect(section.textContent).toContain('凯利比例37.0%')
    expect(section.textContent).toContain('常识比率1.86x')
  })

  it('shows no risk-adjusted section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))
    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('region', { name: '风险调整读数' })).not.toBeInTheDocument()
  })

  it('states the drawdown readings of the run', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      drawdown_readings: { longest_underwater_bars: 76, ulcer_index: 0.0225, martin_ratio: null, recovery_factor: 0.2345 },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const section = await screen.findByRole('region', { name: '回撤读数' })
    expect(section.textContent).toContain('最长水下时间76 根')
    expect(section.textContent).toContain('溃疡指数2.25%')
    expect(section.textContent).toContain('马丁比率—')
    expect(section.textContent).toContain('修复系数0.23')
  })

  it('shows no drawdown reading section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('region', { name: '回撤读数' })).not.toBeInTheDocument()
  })

  it('shows no distribution section when the result states none', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('region', { name: '收益分布' })).not.toBeInTheDocument()
  })

  it('lists the deepest drawdowns of the run', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const table = await screen.findByRole('table', { name: '最深回撤' })
    expect(table.querySelector('tbody')?.textContent).toBe(
      '2024-06-032024-08-23尚未修复7.20%58尚未修复',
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

    const table = await screen.findByRole('table', { name: '交易分析' })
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

    const section = await screen.findByRole('region', { name: '相对 ^GSPC' })
    expect(section.textContent).toContain('基准收益+20.00%')
    expect(section.textContent).toContain('超额收益-5.00%')
    expect(section.textContent).toContain('Beta1.10')
    expect(section.textContent).toContain('上行捕获—')
    expect(runBacktest.mock.lastCall?.[0].benchmark_symbol).toBe('^GSPC')
    // A benchmark path this short has no whole window of beta to read.
    expect(screen.getByText('与基准共享的 bar 不足 126 根，不画滚动 beta')).toBeInTheDocument()
    expect(screen.getByText('曲线不足 126 根 bar，不画滚动夏普比率').tagName).toBe('P')
    expect(screen.getByText('曲线不足 126 根 bar，不画滚动波动率').tagName).toBe('P')
  })

  it('draws the rolling Sharpe and the rolling volatility of a long run beside its benchmark', async () => {
    // 130 marks give one whole 126-bar window on a run that drifts up and zigzags.
    const equity = Array.from({ length: 130 }, (_, i) => ({ date: `2024-01-${String(i + 1).padStart(2, '0')}`, value: (100 + 0.5 * i) * (i % 2 ? 1.02 : 1) }))
    runBacktest.mockResolvedValue({
      ...result,
      equity,
      benchmark: { symbol: '^GSPC', unavailable: false },
      benchmark_equity: equity.map((row) => ({ ...row, value: row.value * 2 })),
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.change(screen.getByLabelText(/基准代码/), { target: { value: '^GSPC' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    expect((await screen.findByRole('heading', { name: '滚动夏普比率(126 根 bar)' })).textContent).toBe(
      '滚动夏普比率(126 根 bar)',
    )
    expect(screen.getByRole('heading', { name: '滚动波动率(126 根 bar)' })).toBeInTheDocument()
  })

  it('draws the Omega curve of the run beside its benchmark\'s', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      benchmark: { symbol: '^GSPC', unavailable: false },
      omega_curve: { run: [[0, 1.4], [0.025, 1.1]], benchmark: [[0, 1.2], [0.05, 0.9]] },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const heading = await screen.findByRole('heading', { name: 'Omega 曲线' })
    expect(heading.parentElement?.textContent).toContain('橙色虚线为基准')
  })

  it('draws no Omega curve when the run states none', async () => {
    runBacktest.mockResolvedValue({ ...result, omega_curve: null })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('heading', { name: 'Omega 曲线' })).toBeNull()
  })

  it('states the rolling windows of the run and leaves out a length it is too short for', async () => {
    runBacktest.mockResolvedValue({
      ...result,
      rolling_windows: {
        rolling_windows_63: 200,
        rolling_positive_share_63: 0.61,
        rolling_windows_252: null,
        rolling_positive_share_252: null,
        rolling_extremes: {
          '63': { best: 0.1205, best_end: '2024-06-28', worst: -0.0801, worst_end: '2024-08-30' },
          '252': null,
        },
      },
      benchmark_rolling_windows: {
        rolling_windows_63: 180,
        rolling_positive_share_63: 0.54,
        rolling_windows_252: null,
        rolling_positive_share_252: null,
        rolling_extremes: { '63': null, '252': null },
      },
    })
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    const region = await screen.findByRole('region', { name: '滚动窗口' })
    expect(region.textContent).toContain('近 3 月窗口赚钱占比61.0% / 200')
    // The benchmark's own windows follow the run's, only the lengths it can hold.
    expect(region.textContent).toContain('基准 近 3 月窗口赚钱占比54.0% / 180')
    expect(region.textContent).toContain('最差 3 月窗口-8.01% (2024-08-30)')
    expect(region.textContent).not.toContain('近 1 年窗口赚钱占比')
  })

  it('leaves the benchmark out of the request and the result when none is named', async () => {
    runBacktest.mockResolvedValue(result)
    render(<BacktestForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.change(screen.getByLabelText(/基准代码/), { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: /开始回测/ }))

    await screen.findByRole('table', { name: '最深回撤' })
    expect(runBacktest.mock.lastCall?.[0]).not.toHaveProperty('benchmark_symbol')
    expect(screen.queryByText(/^vs /)).toBeNull()
    expect(screen.queryByText(/滚动 beta/)).toBeNull()
  })

  it('signs the money of an A-share run in its own unit, not in dollars', async () => {
    runBacktest.mockResolvedValue({ ...result, symbol: '600519' })
    render(<BacktestForm defaultSymbol="600519" />)
    fireEvent.click(await screen.findByRole('button', { name: /开始回测/ }))

    expect(await screen.findByText('¥10,000')).toBeInTheDocument()
    expect(screen.queryByText('$10,000')).not.toBeInTheDocument()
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

    await screen.findByRole('table', { name: '最深回撤' })
    expect(screen.queryByRole('table', { name: '交易分析' })).toBeNull()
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

    const table = await screen.findByRole('table', { name: '成交回合' })
    expect(table.querySelector('caption')?.textContent).toContain('成交回合 · 1 笔')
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
    expect(screen.queryByRole('table', { name: '最深回撤' })).not.toBeInTheDocument()
  })
})


describe('BacktestForm opened from a link', () => {
  it('starts on the stock the link named', () => {
    render(<BacktestForm defaultSymbol="600000" />)
    expect(screen.getByLabelText('股票代码')).toHaveValue('600000')
    // The money is counted in the stock's own unit, so the label follows the code.
    expect(screen.getByLabelText('初始资金（人民币）')).toBeInTheDocument()
  })
})
