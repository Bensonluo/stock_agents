// What a load states about the trailing bars it left out because they carry no price, as
// app/quant/data/loader.py writes it: `unpriced_tail_bars` of `data_meta`. A source can
// answer after the close with the day's volume and no price; such a bar is not a close.

/** What the load left out; null when it states nothing, or nothing that reads. */
export interface UnpricedTailReading {
  names: number
  bars: number
  // The latest date among the bars left out.
  last: string
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isPositiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value > 0
}

const DATE = /^\d{4}-\d{2}-\d{2}$/

/** The bars left out, or null when the load states none or its statement does not read. */
export function readUnpricedTail(raw: unknown): UnpricedTailReading | null {
  if (!isObject(raw)) return null
  const { names, bars, last } = raw
  if (!isPositiveInt(names) || !isPositiveInt(bars) || bars < names) return null
  if (typeof last !== 'string' || !DATE.test(last)) return null
  return { names, bars, last }
}

function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`
}

/** The lines of the note: a title with the counts, then what was done about them. */
export function unpricedTailLines(reading: UnpricedTailReading): string[] {
  return [
    `Unpriced Tail Bars · ${count(reading.names, 'name')} · ${count(reading.bars, 'bar')}`,
    `The source ended those histories with a bar as late as ${reading.last} that carries no price. ` +
      'The bars were left out, and the panel ends on the last bar that has one.',
  ]
}

/** One line for a report's row; '' while the load states nothing or its statement does not read. */
export function unpricedTailLine(dataMeta: Record<string, unknown>): string {
  const reading = readUnpricedTail(dataMeta.unpriced_tail_bars)
  if (reading === null) return ''
  return (
    `Unpriced tail bars: ${count(reading.bars, 'bar')} in ${count(reading.names, 'name')}, as late as ` +
    `${reading.last}, were left out; the panel ends on the last bar that has a price.`
  )
}
