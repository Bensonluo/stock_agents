/** The run read again from the bar its sleeves first named a target. */

export type SinceFirstTarget = {
  date: string
  bars_before: number
  bars: number
  total_return: number
  sharpe: number | null
  max_drawdown: number
  benchmark_total_return: number | null
  benchmark_bars: number | null
  excess_vs_benchmark: number | null
}

function readNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function readCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value : null
}

/**
 * Reads a backtest result's reading of its run from the first target on; null
 * when the result states none or the reading cannot be read.
 */
export function readSinceFirstTarget(result: unknown): SinceFirstTarget | null {
  if (!result || typeof result !== 'object') return null
  const r = (result as Record<string, unknown>).since_first_target
  if (!r || typeof r !== 'object') return null
  const raw = r as Record<string, unknown>
  const date = raw.date
  const barsBefore = readCount(raw.bars_before)
  const bars = readCount(raw.bars)
  const totalReturn = readNumber(raw.total_return)
  if (typeof date !== 'string' || !barsBefore || !bars || totalReturn === null) return null
  return {
    date,
    bars_before: barsBefore,
    bars,
    total_return: totalReturn,
    sharpe: readNumber(raw.sharpe),
    max_drawdown: readNumber(raw.max_drawdown) ?? 0,
    benchmark_total_return: readNumber(raw.benchmark_total_return),
    benchmark_bars: readCount(raw.benchmark_bars),
    excess_vs_benchmark: readNumber(raw.excess_vs_benchmark),
  }
}

/** The note's lines: a title with the date and the bars before it, then the readings. */
export function sinceFirstTargetLines(reading: SinceFirstTarget): string[] {
  const pct = (value: number | null) => (value === null ? '—' : `${(value * 100).toFixed(2)}%`)
  const sharpe =
    reading.sharpe === null ? '—' : (reading.sharpe as number).toFixed(2)
  const benchmark =
    reading.benchmark_total_return === null
      ? ''
      : ` · benchmark ${pct(reading.benchmark_total_return)}${
          reading.excess_vs_benchmark === null ? '' : ` · excess ${pct(reading.excess_vs_benchmark)}`
        }`
  return [
    `Since the First Target · from ${reading.date}`,
    `${reading.bars_before} bars of warm-up came before it, all cash. Read from the close before it, over ${reading.bars} returns: return ${pct(
      reading.total_return,
    )} · Sharpe ${sharpe} · max drawdown ${pct(reading.max_drawdown)}${benchmark}`,
  ]
}
