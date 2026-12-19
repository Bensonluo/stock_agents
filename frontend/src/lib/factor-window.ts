// What a Factor Lab result states about a factor that needs more bars than the
// window held. Such a factor has no value on any date, so its rows read no IC and
// take part in no test; the table alone shows a dash and says no more.

const MAX_LISTED = 8

interface Entry {
  factor: string
  minBars: number
  windowBars: number
}

function isCount(raw: unknown): raw is number {
  return typeof raw === 'number' && Number.isInteger(raw) && raw >= 0
}

export interface FactorWindowReading {
  windowBars: number
  // In the result's factor order, at most the first eight; `unlisted` counts the rest.
  factors: Entry[]
  unlisted: number
}

/** The reading, or null when the result states none or every factor fits the window. */
export function readFactorWindow(result: unknown): FactorWindowReading | null {
  if (typeof result !== 'object' || result === null) return null
  const sheets = (result as { tearsheets?: unknown }).tearsheets
  if (typeof sheets !== 'object' || sheets === null) return null
  const short: Entry[] = []
  let windowBars = 0
  for (const value of Object.values(sheets as Record<string, unknown>)) {
    if (typeof value !== 'object' || value === null) continue
    const sheet = value as Record<string, unknown>
    const { factor_name: name, min_bars: minBars, window_bars: bars } = sheet
    if (typeof name !== 'string' || !isCount(minBars) || !isCount(bars) || bars < 1) continue
    windowBars = bars
    if (minBars > bars) short.push({ factor: name, minBars, windowBars: bars })
  }
  if (short.length === 0) return null
  return { windowBars, factors: short.slice(0, MAX_LISTED), unlisted: Math.max(0, short.length - MAX_LISTED) }
}

export function factorWindowTitle(reading: FactorWindowReading): string {
  return `Factor Window Too Short · ${reading.windowBars} bars in this window`
}

/** The line under the title: which factors need more bars than the window held, and what follows. */
export function factorWindowLines(reading: FactorWindowReading): string[] {
  const lines = reading.factors.map((f) => `${f.factor} needs ${f.minBars} bars and has no value here.`)
  if (reading.unlisted > 0) lines.push(`${reading.unlisted} more factor${reading.unlisted === 1 ? '' : 's'} need more bars.`)
  lines.push('Their rows read no IC and take part in no test. A longer history window gives them a value.')
  return lines
}
