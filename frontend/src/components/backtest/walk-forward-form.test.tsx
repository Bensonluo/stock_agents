// @vitest-environment jsdom
// Component-level lock for the walk-forward form's submit guards, mirroring
// backtest-form.test.tsx (iterations 136-139): a cleared symbol must be
// caught client-side as 股票代码 不能为空 instead of shipping "" (answered by
// pydantic's English 422), and a reversed date range must surface the
// cross-field 日期区间无效 error before the wire. The API spy pins that no
// request leaves the form in either case.
//
// Mock convention (established in signal-quality-card.test.tsx): @/lib/utils
// is a dual-purpose module (API client + shadcn cn()) — an integral module
// mock starves Card/Select/Button of cn before the first assertion, so we
// partially mock: spread the actual module and override only the API
// methods this form calls (getStrategies feeds the mount useEffect and keeps
// the Strategy Select empty; runWalkForward is the submit target).
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

// vi.mock factories are hoisted above every const — the shared spy must be
// created hoisted too or the factory reads it before initialization.
const runWalkForward = vi.hoisted(() => vi.fn())

vi.mock('@/lib/utils', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/utils')>()
  return {
    ...actual,
    API: {
      ...actual.API,
      getStrategies: vi.fn().mockResolvedValue({ strategies: [] }),
      runWalkForward,
    },
  }
})

import { WalkForwardForm } from './WalkForwardForm'

describe('WalkForwardForm input validation', () => {
  it('blocks submit when the symbol is cleared — named error, no API call', async () => {
    render(<WalkForwardForm />)

    const symbol = await screen.findByLabelText(/股票代码/)
    fireEvent.change(symbol, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))

    expect(await screen.findByText(/股票代码 不能为空/)).toBeInTheDocument()
    expect(runWalkForward).not.toHaveBeenCalled()
  })

  it('blocks submit when the range is reversed — cross-field error, no API call', async () => {
    render(<WalkForwardForm />)

    // Defaults are start 2021-01-01 / end 2024-01-01; moving start past end
    // mirrors the backend's end <= start rejection before the wire.
    const start = await screen.findByLabelText(/开始日期/)
    fireEvent.change(start, { target: { value: '2024-06-15' } })
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))

    expect(await screen.findByText(/日期区间无效——结束日期必须晚于开始日期/)).toBeInTheDocument()
    expect(runWalkForward).not.toHaveBeenCalled()
  })
})

describe('WalkForwardForm result', () => {
  it('states the parameter plateau beside parameter stability and per window', async () => {
    const dsr = {
      status: 'ok',
      dsr: 0.6,
      sharpe_annualized: 1.2,
      sr0_annualized: 0.5,
      n_trials: 6,
      trial_sharpe_std_annualized: 0.3,
      oos_bars: 40,
      skew: 0,
      kurtosis: 0,
    }
    runWalkForward.mockResolvedValue({
      configs_tested: 6,
      windows: [
        {
          test_start: '2023-01-03',
          test_end: '2023-04-28',
          chosen_params: { sma_short: 5, sma_long: 40 },
          plateau_share: 0.67,
          train_score: 1.5,
          train_results: [],
          test_metrics: { total_return: 0.02 },
          test_return: 0.02,
        },
        {
          test_start: '2023-05-01',
          test_end: '2023-08-31',
          chosen_params: { sma_short: 10, sma_long: 60 },
          plateau_share: null,
          train_score: 1.1,
          train_results: [],
          test_metrics: { total_return: -0.01 },
          test_return: -0.01,
        },
      ],
      aggregate: {
        windows_run: 2,
        oos_return_mean: 0.005,
        oos_sharpe_mean: 1.0,
        losing_windows: 1,
        worst_window: { test_start: '2023-05-01', test_end: '2023-08-31', test_return: -0.01 },
        param_stability: 0.5,
        plateau_mean: 0.67,
        deflated_sharpe: dsr,
      },
    })
    render(<WalkForwardForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))

    expect(await screen.findByText('参数平台')).toBeInTheDocument()
    expect(screen.getByText('67.0%')).toBeInTheDocument()
    const headings = ['测试窗口', '选中参数', '训练分', '平台', 'OOS 收益']
    const header = screen.getByText('测试窗口').closest('tr')
    expect(Array.from(header?.querySelectorAll('th') ?? []).map((th) => th.textContent)).toEqual(
      headings,
    )
    const rows = Array.from(screen.getAllByText(/sma_short=/).map((cell) => cell.closest('tr')))
    expect(rows.map((row) => row?.children[3].textContent)).toEqual(['67%', '—'])
  })
})
