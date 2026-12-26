import { recentRange, RANGE_PRESETS_YEARS } from '@/lib/date-range'

const NAME: Record<number, string> = { 3: '近 3 年', 5: '近 5 年', 10: '近 10 年' }

interface DateRangePresetsProps {
  onPick: (start: string, end: string) => void
  disabled?: boolean
}

/** Quick spans ending today, beside the two date fields a reader fills by hand. */
export function DateRangePresets({ onPick, disabled = false }: DateRangePresetsProps) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm" aria-label="常用区间">
      <span className="text-slate-600">常用区间</span>
      {RANGE_PRESETS_YEARS.map((years) => (
        <button
          key={years}
          type="button"
          disabled={disabled}
          onClick={() => {
            const range = recentRange(years)
            onPick(range.start, range.end)
          }}
          className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          {NAME[years]}
        </button>
      ))}
    </div>
  )
}
