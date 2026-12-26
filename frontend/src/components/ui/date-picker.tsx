import * as React from 'react'
import { NativeSelect } from './native-select'

// A native date control shows its fields in the browser's language; the lists offer one year back and five ahead
// unless a field names its own reach, as a historical range does.
const YEARS_BEFORE = 1
const YEARS_AFTER = 5

const pad = (n: number) => String(n).padStart(2, '0')

/** `YYYY-MM-DD` from its three parts; an empty string when one does not read. */
const joinDate = (year: string, month: string, day: string) =>
  year && month && day ? `${year}-${pad(Number(month))}-${pad(Number(day))}` : ''

const split = (value: string): [string, string, string] => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  return m ? [m[1], m[2], m[3]] : ['', '', '']
}

export interface DatePickerProps {
  value: string
  onChange: (value: string) => void
  /** Adds a control that empties the date, for a field a reader may leave out. */
  clearable?: boolean
  'aria-label'?: string
  className?: string
  disabled?: boolean
  /** Takes the empty choice away, for a date a form cannot do without. */
  required?: boolean
  /** How many whole years before this one the year list reaches. */
  yearsBefore?: number
  /** How many whole years after this one the year list reaches. */
  yearsAfter?: number
}

/** A date stated in the page's words: one list each for the year, the month and the day. */
export function DatePicker({ value, onChange, clearable = false, 'aria-label': label = '日期', className, disabled, required = false, yearsBefore = YEARS_BEFORE, yearsAfter = YEARS_AFTER }: DatePickerProps) {
  // The parts a reader has chosen so far; a date not complete yet reaches no one, so they are held here.
  const [draft, setDraft] = React.useState<[string, string, string] | null>(null)
  const [year, month, day] = value ? split(value) : draft ?? ['', '', '']
  const thisYear = new Date().getFullYear()
  const current = Number(year) || thisYear
  const first = Math.min(thisYear - yearsBefore, current)
  const last = Math.max(thisYear + yearsAfter, current)
  const years: string[] = []
  for (let y = first; y <= last; y++) years.push(String(y))
  const daysInMonth = year && month ? new Date(Number(year), Number(month), 0).getDate() : 31
  const days = Math.max(daysInMonth, Number(day) || 0)
  const read = (next: [string, string, string]) => {
    setDraft(next)
    const nextValue = joinDate(next[0], next[1], next[2])
    if (nextValue && nextValue !== value) onChange(nextValue)
  }
  return (
    <div role="group" aria-label={label} className={className ?? 'flex flex-wrap items-center gap-2'}>
      <NativeSelect aria-label="年" className="h-9 w-[6.5rem]" value={year} disabled={disabled}
        onChange={(e) => read([e.target.value, month, day])}>
        {!required && <option value="">—</option>}
        {years.map((y) => <option key={y} value={y}>{y} 年</option>)}
      </NativeSelect>
      <NativeSelect aria-label="月" className="h-9 w-[5.5rem]" value={month} disabled={disabled}
        onChange={(e) => read([year, e.target.value, day])}>
        {!required && <option value="">—</option>}
        {Array.from({ length: 12 }, (_, i) => pad(i + 1)).map((m) => <option key={m} value={m}>{Number(m)} 月</option>)}
      </NativeSelect>
      <NativeSelect aria-label="日" className="h-9 w-[5.5rem]" value={day} disabled={disabled}
        onChange={(e) => read([year, month, e.target.value])}>
        {!required && <option value="">—</option>}
        {Array.from({ length: days }, (_, i) => pad(i + 1)).map((d) => <option key={d} value={d}>{Number(d)} 日</option>)}
      </NativeSelect>
      {clearable && value && (
        <button type="button" className="text-xs text-slate-600 underline-offset-2 hover:underline" disabled={disabled}
          onClick={() => { setDraft(['', '', '']); onChange('') }}>清除</button>
      )}
    </div>
  )
}
