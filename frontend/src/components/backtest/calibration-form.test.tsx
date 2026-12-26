// @vitest-environment jsdom
// Component-level lock for the calibration form's submit guards, mirroring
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
// the Strategy Select empty; calibrateSignals is the submit target).
import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

// vi.mock factories are hoisted above every const — the shared spy must be
// created hoisted too or the factory reads it before initialization.
const calibrateSignals = vi.hoisted(() => vi.fn())

vi.mock('@/lib/utils', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/utils')>()
  return {
    ...actual,
    API: {
      ...actual.API,
      getStrategies: vi.fn().mockResolvedValue({ strategies: [] }),
      calibrateSignals,
    },
  }
})

import { CalibrationForm } from './CalibrationForm'

describe('CalibrationForm input validation', () => {
  it('blocks submit when the symbol is cleared — named error, no API call', async () => {
    render(<CalibrationForm />)

    const symbol = await screen.findByLabelText(/股票代码/)
    fireEvent.change(symbol, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /开始校准/ }))

    expect(await screen.findByText(/股票代码 不能为空/)).toBeInTheDocument()
    expect(calibrateSignals).not.toHaveBeenCalled()
  })

  it('blocks submit when the range is reversed — cross-field error, no API call', async () => {
    render(<CalibrationForm />)

    // The form opens on a range ending today; moving the end before the start
    // mirrors the backend's end <= start rejection before the wire.
    fireEvent.change(await screen.findByLabelText(/股票代码/), { target: { value: 'AAPL' } })
    const end = within(await screen.findByRole('group', { name: '结束日期' }))
    fireEvent.change(end.getByLabelText('年'), { target: { value: '2020' } })
    fireEvent.change(end.getByLabelText('月'), { target: { value: '01' } })
    fireEvent.change(end.getByLabelText('日'), { target: { value: '01' } })
    fireEvent.click(screen.getByRole('button', { name: /开始校准/ }))

    expect(await screen.findByText(/日期区间无效——结束日期必须晚于开始日期/)).toBeInTheDocument()
    expect(calibrateSignals).not.toHaveBeenCalled()
  })
})

describe('CalibrationForm opening state', () => {
  it('opens with no stock picked and a range ending today', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 26))
    try {
      render(<CalibrationForm />)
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

describe('CalibrationForm field hints', () => {
  it('states the unit under each period field', async () => {
    render(<CalibrationForm />)

    const short = await screen.findByLabelText('短周期')
    expect(document.getElementById(short.getAttribute('aria-describedby') ?? '')).toHaveTextContent('K 线平均')
  })
})
