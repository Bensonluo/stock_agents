// The spans a reader may choose beside a range picked by hand; three is where the row stops.
export const RANGE_PRESETS_YEARS = [3, 5, 10] as const

const pad = (n: number) => String(n).padStart(2, '0')

/** A calendar date as `YYYY-MM-DD`, read in the machine's own time zone. */
export function formatYmd(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** The range of the last `years` whole years that ends on `today` (a Feb 29 opening reads Mar 1 in a shorter year). */
export function recentRange(years: number, today: Date = new Date()): { start: string; end: string } {
  const end = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  const year = end.getFullYear() - years
  // The day is held to what the opening month holds, so a Feb 29 does not roll into March.
  const day = Math.min(end.getDate(), new Date(year, end.getMonth() + 1, 0).getDate())
  const start = formatYmd(new Date(year, end.getMonth(), day))
  return { start, end: formatYmd(end) }
}
