// What a Factor Lab result states about its IC tests read as one family
// (`multiple_testing`). Each NW t-statistic in the table answers a single-test
// question; a run makes one test per factor and horizon, and reading each alone
// overstates how many of them hold.

export interface MultipleTestingRow {
  factor: string
  horizon: number
  tStat: number
  significant: boolean
}

export interface MultipleTestingReading {
  factors: number
  tests: number
  cleared: number
  // Factor and horizon pairs that read no t-statistic; 0 when every pair read one.
  unread: number
  // The p-value a test has to clear to hold at the family-wise rate; null when nothing read.
  pThreshold: number | null
  conventionalT: number
  hlzT: number
  // Valid rows, at most the first 400; each carries the t-statistic the count was made from.
  rows: MultipleTestingRow[]
}

const MAX_ROWS = 400

function isScore(raw: unknown): raw is number {
  return typeof raw === 'number' && Number.isFinite(raw)
}

/** The reading, or null when the result states none or reads no test. */
export function readMultipleTesting(result: unknown): MultipleTestingReading | null {
  if (typeof result !== 'object' || result === null) return null
  const raw = (result as { multiple_testing?: unknown }).multiple_testing
  if (typeof raw !== 'object' || raw === null) return null
  const block = raw as Record<string, unknown>
  if (block['method'] !== 'bonferroni') return null
  const factors = block['factors']
  const tests = block['tests']
  const cleared = block['cleared']
  if (!isScore(factors) || !isScore(tests) || !isScore(cleared)) return null
  if (tests <= 0 || !Array.isArray(block['rows'])) return null
  const conventionalT = isScore(block['conventional_t']) ? block['conventional_t'] : 2
  const hlzT = isScore(block['hlz_t']) ? block['hlz_t'] : 3
  const threshold = block['p_threshold']
  const rows: MultipleTestingRow[] = []
  for (const entry of block['rows'].slice(0, MAX_ROWS)) {
    if (typeof entry !== 'object' || entry === null) continue
    const row = entry as Record<string, unknown>
    if (typeof row['factor'] !== 'string' || !isScore(row['horizon'])) continue
    if (!isScore(row['t_stat_nw']) || typeof row['significant'] !== 'boolean') continue
    rows.push({
      factor: row['factor'],
      horizon: row['horizon'],
      tStat: row['t_stat_nw'],
      significant: row['significant'],
    })
  }
  if (rows.length === 0) return null
  return {
    factors,
    tests,
    cleared,
    unread: isScore(block['unread']) && block['unread'] > 0 ? block['unread'] : 0,
    pThreshold: isScore(threshold) ? threshold : null,
    conventionalT,
    hlzT,
    rows,
  }
}

/**
 * The line under the title: how many tests hold at the family-wise rate, and, for
 * scale, how many of the t-statistics read are past the single-test convention and
 * past the hurdle Harvey, Liu and Zhu (2016) name for a new factor. It also says
 * what the count covers.
 */
export function multipleTestingVerdict(reading: MultipleTestingReading): string {
  const counted = reading.rows.length
  const magnitude = (cutoff: number): number =>
    reading.rows.filter((row) => Math.abs(row.tStat) >= cutoff).length
  const threshold = reading.pThreshold === null ? '' : ` (p 不超过 ${reading.pThreshold.toPrecision(2)})`
  const unread =
    reading.unread === 0
      ? ''
      : ` ${reading.tests + reading.unread} 个因子与周期组合里有 ${reading.unread} 个读不到 t 值。`
  const scale =
    counted === 0
      ? ''
      : ` 读到 t 值的 ${counted} 项里,${magnitude(reading.conventionalT)} 项的绝对值不低于 ${reading.conventionalT.toFixed(1)}(单项检验的惯例),${magnitude(reading.hlzT)} 项不低于 ${reading.hlzT.toFixed(1)}(Harvey、Liu 与 Zhu (2016) 为新因子给出的门槛)。`
  return `${reading.cleared} / ${reading.tests} 项检验在族错误率下成立${threshold}。${unread}${scale} 计数只覆盖这次运行的 ${reading.factors} 个因子与周期,不含之前运行里试过的因子。`
}
