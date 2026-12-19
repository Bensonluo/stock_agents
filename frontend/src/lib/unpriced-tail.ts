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
  return `${n} ${noun}`
}

/** The lines of the note: a title with the counts, then what was done about them. */
export function unpricedTailLines(reading: UnpricedTailReading): string[] {
  return [
    `未定价行情 · ${count(reading.names, '只')} · ${count(reading.bars, '根')}`,
    `数据源在这些股票的行情末尾给出了最晚到 ${reading.last} 的 bar,但其中没有价格。这些 bar 已被留下,` +
      '行情截至最后一根有价格的 bar。',
  ]
}

/** One line for a report's row; '' while the load states nothing or its statement does not read. */
export function unpricedTailLine(dataMeta: Record<string, unknown>): string {
  const reading = readUnpricedTail(dataMeta.unpriced_tail_bars)
  if (reading === null) return ''
  return (
    `未定价行情:${count(reading.bars, '根')} / ${count(reading.names, '只')},最晚到 ${reading.last},已被留下; ` +
    '行情截至最后一根有价格的 bar。'
  )
}
