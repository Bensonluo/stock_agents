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
import { fireEvent, render, screen, within } from '@testing-library/react'
import { marketCashUnitZh } from '@/lib/format'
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
  it('names the step in the page’s words, without an English method name', () => {
    render(<WalkForwardForm />)
    expect(screen.getByRole('heading', { name: '滚动选参' })).toBeInTheDocument()
    expect(screen.getByText(/折减夏普比率/)).toBeInTheDocument()
    expect(screen.queryByText(/Walk-forward/)).not.toBeInTheDocument()
  })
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

    // The form opens on a range ending today; moving the end before the start
    // mirrors the backend's end <= start rejection before the wire.
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    const end = within(await screen.findByRole('group', { name: '结束日期' }))
    fireEvent.change(end.getByLabelText('年'), { target: { value: '2020' } })
    fireEvent.change(end.getByLabelText('月'), { target: { value: '01' } })
    fireEvent.change(end.getByLabelText('日'), { target: { value: '01' } })
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))

    expect(await screen.findByText(/日期区间无效——结束日期必须晚于开始日期/)).toBeInTheDocument()
    expect(runWalkForward).not.toHaveBeenCalled()
  })
})

describe('WalkForwardForm result', () => {
  it('reads a known backend refusal in the page words and keeps an unknown one as stated', async () => {
    runWalkForward.mockResolvedValueOnce({
      windows: [],
      configs_tested: [],
      aggregate: { error: 'not enough data for one train+test window' },
    })
    render(<WalkForwardForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))
    expect(
      await screen.findByText(/这段日期里的行情不够跑一个训练窗口加一个测试窗口/),
    ).toBeInTheDocument()
    expect(
      screen.queryByText('not enough data for one train+test window'),
    ).not.toBeInTheDocument()

    runWalkForward.mockRejectedValueOnce(new Error('Missing required column close'))
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))
    expect(await screen.findByText('Missing required column close')).toBeInTheDocument()
  })

  it('states the parameter plateau beside parameter stability and per window', async () => {
    const dsr = {
      status: 'ok',
      dsr: 0.6,
      sharpe_annualized: 1.2,
      sr0_annualized: 0.5,
      n_trials: 3,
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
        plateau_band: 0.2,
        deflated_sharpe: dsr,
      },
    })
    render(<WalkForwardForm />)
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    fireEvent.click(screen.getByRole('button', { name: /开始选参/ }))

    expect(await screen.findByText('参数平台')).toBeInTheDocument()
    // The result reads in the page's words: no English method name, no raw metric key.
    expect(screen.getByText('滚动选参结果')).toBeInTheDocument()
    // One evaluation per combination per window: the two counts are named apart.
    expect(screen.getByText('比较 3 种参数组合 · 2 个窗口 · 共 6 次评估')).toBeInTheDocument()
    expect(screen.getByText('参与比较的参数组合')).toBeInTheDocument()
    // The hurdle is named in words: no symbol a reader has to look up.
    expect(screen.getByText('运气能到的夏普比率（年化）')).toBeInTheDocument()
    expect(screen.queryByText(/SR₀/)).not.toBeInTheDocument()
    // The two readings that need a definition are closed under the note, each with its meaning.
    expect(screen.getByText('指标说明 · 4 项')).toBeInTheDocument()
    expect(screen.getByText('峰度 0.00')).toBeInTheDocument()
    expect(screen.getByText('极端窗口有多少：0 是常态的基准，越大极端窗口越多。')).toBeInTheDocument()
    expect(screen.getByText('峰度 0.00').closest('details')).not.toHaveAttribute('open')
    expect(screen.getByText('折减夏普比率（DSR）')).toBeInTheDocument()
    // The band is read from the result, not fixed in the page's words.
    expect(screen.getByText(/相邻参数在训练段的成绩也靠前的占比（前 20%）/, { exact: false })).toBeInTheDocument()
    expect(screen.getByText('样本外夏普比率（年化）')).toBeInTheDocument()
    expect(screen.getByText('尚不能把这个夏普比率与选参噪音区分开')).toBeInTheDocument()
    expect(screen.getByText('67.0%')).toBeInTheDocument()
    const headings = ['测试窗口', '选中参数', '训练分', '平台', '样本外收益']
    const header = screen.getByText('测试窗口').closest('tr')
    expect(Array.from(header?.querySelectorAll('th') ?? []).map((th) => th.textContent)).toEqual(
      headings,
    )
    const rows = Array.from(screen.getAllByText(/短周期 \d+ · 长周期 \d+/).map((cell) => cell.closest('tr')))
    expect(rows.map((row) => row?.children[3].textContent)).toEqual(['67%', '—'])
  })
})

describe('WalkForwardForm opening state', () => {
  it('opens with no stock picked and a range ending today', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 26))
    try {
      render(<WalkForwardForm />)
      expect(await screen.findByLabelText('股票代码')).toHaveValue('')
      const end = within(screen.getByRole('group', { name: '结束日期' }))
      expect(end.getByLabelText('年')).toHaveValue('2026')
      expect(end.getByLabelText('月')).toHaveValue('12')
      expect(end.getByLabelText('日')).toHaveValue('26')
      const start = within(screen.getByRole('group', { name: '开始日期' }))
      expect(start.getByLabelText('年')).toHaveValue('2023')
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('WalkForwardForm field hints', () => {
  it('states the unit under each period candidate list', async () => {
    render(<WalkForwardForm />)

    for (const name of ['短周期候选', '长周期候选']) {
      const field = await screen.findByLabelText(name)
      expect(document.getElementById(field.getAttribute('aria-describedby') ?? '')).toHaveTextContent('K 线根数')
    }
  })
})

it('names the money the initial cash counts in, following the market', async () => {
  render(<WalkForwardForm />)
  expect(await screen.findByLabelText('初始资金（美元）')).toBeInTheDocument()

  // The market picker is a Radix listbox; the unit of each market is read in format.test.ts.
  expect(marketCashUnitZh('cn')).toBe('人民币')
})
