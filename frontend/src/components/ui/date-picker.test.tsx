// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { DatePicker } from './date-picker'

const LAST_YEAR = String(new Date().getFullYear() - 1)
const NEXT_YEAR = String(new Date().getFullYear() + 1)

function Harness({ clearable = false, required = false }: { clearable?: boolean; required?: boolean }) {
  const [value, setValue] = useState('')
  return <><DatePicker value={value} onChange={setValue} clearable={clearable} required={required} aria-label="到期日" /><output data-testid="out">{value}</output></>
}

describe('DatePicker', () => {
  it('names its fields in Chinese and offers a year back and five ahead', () => {
    render(<DatePicker value="" onChange={() => {}} aria-label="到期日" />)
    expect(screen.getByRole('group', { name: '到期日' })).toBeInTheDocument()
    const years = screen.getByLabelText('年') as HTMLSelectElement
    expect(Array.from(years.options).map((o) => o.value)).toContain(LAST_YEAR)
    expect(Array.from(years.options).map((o) => o.value)).toContain(String(new Date().getFullYear() + 5))
    expect(screen.getByRole('option', { name: '3 月' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '31 日' })).toBeInTheDocument()
  })

  it('reaches only into the past when a field names that reach', () => {
    const thisYear = new Date().getFullYear()
    render(<DatePicker value="" onChange={() => {}} aria-label="开始日期" required yearsBefore={15} yearsAfter={0} />)
    const years = Array.from((screen.getByLabelText('年') as HTMLSelectElement).options).map((o) => Number(o.value))
    expect(years).not.toContain(NEXT_YEAR)
    expect(years).not.toContain(thisYear + 5)
    expect(years).toContain(thisYear - 15)
  })

  it('states a full date only once all three are chosen and keeps the year it holds', () => {
    const onChange = vi.fn()
    const { rerender } = render(<DatePicker value="" onChange={onChange} />)
    fireEvent.change(screen.getByLabelText('年'), { target: { value: NEXT_YEAR } })
    fireEvent.change(screen.getByLabelText('月'), { target: { value: '02' } })
    expect(onChange).not.toHaveBeenCalled()
    expect(screen.queryByRole('option', { name: '30 日' })).not.toBeInTheDocument()
    rerender(<DatePicker value={`${NEXT_YEAR}-02-28`} onChange={onChange} />)
    expect(screen.getByLabelText('年')).toHaveValue(NEXT_YEAR)
    expect(screen.getByLabelText('日')).toHaveValue('28')
    fireEvent.change(screen.getByLabelText('日'), { target: { value: '15' } })
    expect(onChange).toHaveBeenLastCalledWith(`${NEXT_YEAR}-02-15`)
  })

  it('lets a reader clear an optional date', () => {
    render(<Harness clearable />)
    expect(screen.queryByRole('button', { name: '清除' })).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('年'), { target: { value: NEXT_YEAR } })
    fireEvent.change(screen.getByLabelText('月'), { target: { value: '02' } })
    fireEvent.change(screen.getByLabelText('日'), { target: { value: '15' } })
    expect(screen.getByTestId('out')).toHaveTextContent(`${NEXT_YEAR}-02-15`)
    fireEvent.click(screen.getByRole('button', { name: '清除' }))
    expect(screen.getByTestId('out')).toHaveTextContent(/^$/)
  })

  it('offers no empty choice when the date is required', () => {
    const { container } = render(<Harness required />)
    for (const select of container.querySelectorAll('select')) {
      expect(select.options[0].textContent).not.toBe('—')
      expect(Array.from(select.options).some((o) => o.value === '')).toBe(false)
    }
  })
})
