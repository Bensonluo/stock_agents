// What a walk-forward result states about the probability of backtest overfitting,
// when the request asked for it (`estimate_pbo`). Bailey, Borwein, López de Prado
// and Zhu (2017): cut the blocks of out-of-sample results into halves every way,
// take the candidate that led in one half, and see where it ranks in the other.

export interface PboReading {
  // The share of splits whose in-sample leader ranked in the lower half out of sample.
  pbo: number
  combinations: number
  blocks: number
  blocksLeftOut: number
  strategies: number
  medianLogit: number
}

function isScore(raw: unknown): raw is number {
  return typeof raw === 'number' && Number.isFinite(raw)
}

function isCount(raw: unknown): raw is number {
  return typeof raw === 'number' && Number.isInteger(raw) && raw >= 0
}

/**
 * The reading, or null when the result states none: the request did not ask for
 * it, or too few folds read to split.
 */
export function readPbo(result: unknown): PboReading | null {
  if (typeof result !== 'object' || result === null) return null
  const raw = (result as { pbo?: unknown }).pbo
  if (typeof raw !== 'object' || raw === null) return null
  const block = raw as Record<string, unknown>
  const { pbo, combinations, blocks, blocks_left_out, strategies, median_logit } = block
  if (!isScore(pbo) || pbo < 0 || pbo > 1) return null
  if (!isCount(combinations) || combinations < 1 || !isCount(blocks) || !isCount(strategies)) return null
  if (!isCount(blocks_left_out) || !isScore(median_logit)) return null
  return {
    pbo,
    combinations,
    blocks,
    blocksLeftOut: blocks_left_out,
    strategies,
    medianLogit: median_logit,
  }
}

/** The splits whose in-sample leader ranked in the lower half out of sample. */
export function pboLowerHalfSplits(reading: PboReading): number {
  return Math.round(reading.pbo * reading.combinations)
}

/**
 * The line under the title: how many splits read, in how many the leader ranked
 * low out of sample, and what the count rests on. Nothing is called good or bad.
 */
export function pboVerdict(reading: PboReading): string {
  const lower = pboLowerHalfSplits(reading)
  const leftOut =
    reading.blocksLeftOut === 0
      ? ''
      : ` ${reading.blocksLeftOut} block${reading.blocksLeftOut === 1 ? '' : 's'} of the run could not be used.`
  const lean =
    reading.medianLogit === 0
      ? 'The in-sample leaders ranked evenly above and below the median out of sample.'
      : reading.medianLogit > 0
        ? 'On median the in-sample leaders ranked above the middle out of sample.'
        : 'On median the in-sample leaders ranked below the middle out of sample.'
  return `In ${lower} of ${reading.combinations} splits the candidate that led in sample ranked in the lower half out of sample, among ${reading.strategies} candidates over ${reading.blocks} out-of-sample blocks.${leftOut} ${lean}`
}
