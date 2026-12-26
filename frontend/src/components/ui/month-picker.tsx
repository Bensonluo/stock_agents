import * as React from 'react'
import { NativeSelect } from './native-select'

// The latest years offered; a native month control shows its months in the browser's language.
const YEARS_OFFERED = 5
const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1)

const pad = (n: number) => String(n).padStart(2, '0')

/** `YYYY-MM` from a year and a month; an empty string when either does not read. */
const joinMonth = (year: string, month: string) => (year && month ? `${year}-${pad(Number(month))}` : '')

export interface MonthPickerProps {
  value: string
  onChange: (value: string) => void
  'aria-label'?: string
  className?: string
  disabled?: boolean
}

/** A month stated in the page's words: one list for the year, one for the month. */
export function MonthPicker({ value, onChange, 'aria-label': label = '月份', className, disabled }: MonthPickerProps) {
  const parts = /^(\d{4})-(\d{2})$/.exec(value)
  const year = parts?.[1] ?? ''
  const month = parts?.[2] ?? ''
  const thisYear = new Date().getFullYear()
  const last = Math.max(thisYear, Number(year) || thisYear)
  const years = Array.from({ length: YEARS_OFFERED }, (_, i) => String(last - i))
  const read = (nextYear: string, nextMonth: string) => {
    const next = joinMonth(nextYear, nextMonth)
    if (next && next !== value) onChange(next)
  }
  return (
    <div role="group" aria-label={label} className={className ?? 'flex items-center gap-2'}>
      <NativeSelect aria-label="年" className="h-9 w-[6.5rem]" value={year} disabled={disabled}
        onChange={(e) => read(e.target.value, month)}>
        {!years.includes(year) && <option value={year}>{year}</option>}
        {years.map((y) => <option key={y} value={y}>{y} 年</option>)}
      </NativeSelect>
      <NativeSelect aria-label="月" className="h-9 w-[5.5rem]" value={month} disabled={disabled}
        onChange={(e) => read(year, e.target.value)}>
        {MONTHS.map((m) => <option key={m} value={pad(m)}>{m} 月</option>)}
      </NativeSelect>
    </div>
  )
}
