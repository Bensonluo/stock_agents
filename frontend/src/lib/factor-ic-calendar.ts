// What a Factor Lab result states about when its rank IC was made: the IC read
// again by calendar month and by year, the way Alphalens' monthly IC heatmap
// reads a factor. A whole-window mean is one number over every year of it.

import { signedShade } from './cell-shade'

// The IC at and beyond which a cell is shaded at full strength.
const FULL_SHADE_IC = 0.05

export const MAX_MONTH_ROWS = 60
export const MAX_YEAR_ROWS = 12

export interface IcMonthRow {
  period: string
  // One cell per listed factor in the reading's order; null where the factor states none.
  cells: (number | null)[]
}

export interface IcYearRow {
  period: string
  cells: { icMean: number | null; tStatNw: number | null }[]
}

export interface IcCalendarReading {
  horizon: string
  factors: string[]
  months: IcMonthRow[]
  years: IcYearRow[]
}

function isNum(raw: unknown): raw is number {
  return typeof raw === 'number' && Number.isFinite(raw)
}

function calendarOf(sheet: unknown, horizon: string): { yearly: Record<string, unknown>[]; monthly: Record<string, unknown>[] } | null {
  if (typeof sheet !== 'object' || sheet === null) return null
  const horizons = (sheet as { horizons?: unknown }).horizons
  if (typeof horizons !== 'object' || horizons === null) return null
  const metrics = (horizons as Record<string, unknown>)[horizon]
  if (typeof metrics !== 'object' || metrics === null) return null
  const calendar = (metrics as { ic_calendar?: unknown }).ic_calendar
  if (typeof calendar !== 'object' || calendar === null) return null
  const { yearly, monthly } = calendar as { yearly?: unknown; monthly?: unknown }
  if (!Array.isArray(yearly) || !Array.isArray(monthly)) return null
  return { yearly: yearly as Record<string, unknown>[], monthly: monthly as Record<string, unknown>[] }
}

function latest<T>(rows: T[], cap: number): T[] {
  return rows.length > cap ? rows.slice(-cap) : rows
}

function num(value: unknown): number | null {
  return isNum(value) ? value : null
}

// The horizon the reading falls back to when the asked-for one is not stated:
// the shortest the sheet states.
export function shortestHorizon(sheet: unknown): string {
  const horizons = (sheet as { horizons?: Record<string, unknown> }).horizons ?? {}
  const keys = Object.keys(horizons).map(Number).filter((n) => Number.isFinite(n)).sort((a, b) => a - b)
  return keys.length > 0 ? String(keys[0]) : ''
}

type YearCell = { icMean: number | null; tStatNw: number | null }

interface SheetReading {
  name: string
  horizon: string
  monthMap: Map<string, number | null>
  yearMap: Map<string, YearCell>
}

function readSheet(sheet: unknown, asked: string): Omit<SheetReading, 'name' | 'horizon'> | null {
  const fallback = shortestHorizon(sheet)
  const calendar = calendarOf(sheet, asked) ?? calendarOf(sheet, fallback)
  if (!calendar || (calendar.yearly.length === 0 && calendar.monthly.length === 0)) return null
  const monthMap = new Map<string, number | null>()
  for (const cell of calendar.monthly) {
    if (typeof cell.month === 'string') monthMap.set(cell.month, num(cell.ic_mean))
  }
  const yearMap = new Map<string, { icMean: number | null; tStatNw: number | null }>()
  for (const row of calendar.yearly) {
    if (typeof row.year === 'number') yearMap.set(String(row.year), { icMean: num(row.ic_mean), tStatNw: num(row.t_stat_nw) })
  }
  return { monthMap, yearMap }
}

/** The reading, or null when no factor states a calendar. */
export function buildIcCalendar(result: unknown, horizon: string): IcCalendarReading | null {
  if (typeof result !== 'object' || result === null) return null
  const sheets = (result as { tearsheets?: unknown }).tearsheets
  if (typeof sheets !== 'object' || sheets === null) return null
  const readings: SheetReading[] = []
  for (const sheet of Object.values(sheets as Record<string, unknown>)) {
    const reading = readSheet(sheet, horizon)
    if (!reading) continue
    const name = (sheet as { factor_name?: unknown }).factor_name
    if (typeof name !== 'string') continue
    readings.push({ name, horizon: calendarOf(sheet, horizon) ? horizon : shortestHorizon(sheet), ...reading })
  }
  if (readings.length === 0) return null
  const periods = (mapFor: (r: SheetReading) => Map<string, unknown>) =>
    [...new Set(readings.flatMap((r) => [...mapFor(r).keys()]))].sort()
  const months = periods((r) => r.monthMap)
  const years = periods((r) => r.yearMap)
  return {
    // The shortest horizon any listed factor fell back to.
    horizon: readings.reduce((low, r) => (Number(r.horizon) < Number(low) ? r.horizon : low), readings[0].horizon),
    factors: readings.map((r) => r.name),
    months: latest(months, MAX_MONTH_ROWS).map((period) => ({ period, cells: readings.map((r) => r.monthMap.get(period) ?? null) })),
    years: latest(years, MAX_YEAR_ROWS).map((period) => ({
      period,
      cells: readings.map((r) => r.yearMap.get(period) ?? { icMean: null, tStatNw: null }),
    })),
  }
}

/** A cell's background: deeper with the size of the IC, green when positive, red when negative. */
export function cellShade(ic: number | null): string {
  return signedShade(ic, FULL_SHADE_IC)
}
