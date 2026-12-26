// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MonthPicker } from './month-picker'

describe('MonthPicker', () => {
  it('names the year and month in Chinese and states the month on either change', () => {
    const onChange = vi.fn()
    render(<MonthPicker value="2026-12" onChange={onChange} />)
    const group = screen.getByRole('group', { name: '月份' })
    expect(group.textContent).toContain('年')
    expect([...group.querySelectorAll('option')].map((o) => o.textContent)).toContain('12 月')
    fireEvent.change(screen.getByLabelText('月'), { target: { value: '01' } })
    expect(onChange).toHaveBeenLastCalledWith('2026-01')
    fireEvent.change(screen.getByLabelText('年'), { target: { value: '2025' } })
    // The value on the wire has not moved yet, so the year changes under the month first read.
    expect(onChange).toHaveBeenLastCalledWith('2025-12')
  })

  it('offers the latest five years and keeps a year outside them selectable', () => {
    render(<MonthPicker value="2019-03" onChange={() => {}} />)
    const years = [...screen.getByLabelText('年').querySelectorAll('option')].map((o) => o.value)
    expect(years).toContain('2019')
    expect(years).toContain(String(new Date().getFullYear() - 4))
    expect(years.length).toBe(6)
  })
})
