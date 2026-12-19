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
      : ` · 基准 ${pct(reading.benchmark_total_return)}${
          reading.excess_vs_benchmark === null ? '' : ` · 超额 ${pct(reading.excess_vs_benchmark)}`
        }`
  return [
    `从首个目标日起 · ${reading.date}`,
    `它之前有 ${reading.bars_before} 根 bar 的预热,全部为现金。从前一日收盘起读,共 ${reading.bars} 个收益:收益 ${pct(
      reading.total_return,
    )} · 夏普比率 ${sharpe} · 最大回撤 ${pct(reading.max_drawdown)}${benchmark}`,
  ]

}
