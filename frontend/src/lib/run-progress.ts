/**
 * How a research run of the agent path states how far along it is.
 *
 * A run's iteration cap is not a total: it ends when the agent has its answer,
 * which is often a few rounds in. Reading `round / cap` as a percentage states a
 * share of work done that nothing measured, and a run that ends early shows a
 * bar stopping at a quarter. What is measured here is the time run, so the bar
 * follows the clock against the time such a run usually takes (it only moves
 * forward), and the rounds are counted as a count.
 */
export const USUAL_RUN_MS = { low: 60_000, high: 120_000 } as const

/** The same duration, as the research form states it to the reader. */
export const USUAL_RUN_LABEL = '1 到 2 分钟'

/** The share the bar holds at once a run has used up its usual time. */
const LONG_RUN_SHARE = 95

export function formatElapsed(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  return s >= 60 ? `${Math.floor(s / 60)} 分 ${s % 60} 秒` : `${s} 秒`
}

export interface RunProgressInput {
  elapsedMs: number | null
  /** The iteration the run is on, counted from 0 before the first round. */
  iteration: number
  maxIterations: number
  status: 'processing' | 'completed' | 'failed'
}

export interface RunProgressReading {
  /** `已运行 17 秒`, or `用时 37 秒` once the run has ended. */
  elapsed: string
  /** `第 2 轮 · 最多 15 轮`; nothing when the run states no cap. */
  rounds: string | null
  /** What the reader may expect, in a sentence: the usual time, or that this run is taking longer. */
  expectation: string | null
  /** The bar's value, 0 to 100. */
  bar: number
}

export function readRunProgress(input: RunProgressInput): RunProgressReading {
  const ended = input.status !== 'processing'
  const elapsed = input.elapsedMs === null ? null : Math.max(0, input.elapsedMs)
  const elapsedText = elapsed === null ? '计时不可用' : ended ? `用时 ${formatElapsed(elapsed)}` : `已运行 ${formatElapsed(elapsed)}`
  const max = Number.isFinite(input.maxIterations) ? Math.floor(input.maxIterations) : 0
  const rounds = max > 0 ? `第 ${input.iteration} 轮 · 最多 ${max} 轮` : null
  let expectation: string | null = null
  let bar: number
  if (ended) {
    bar = 100
  } else if (elapsed === null) {
    expectation = `通常 ${USUAL_RUN_LABEL}`
    bar = 0
  } else {
    bar = Math.min(LONG_RUN_SHARE, Math.round((elapsed / USUAL_RUN_MS.high) * 100))
    if (elapsed >= USUAL_RUN_MS.high) expectation = '比通常久，仍在运行'
    else expectation = `通常 ${USUAL_RUN_LABEL}`
  }
  return { elapsed: elapsedText, rounds, expectation, bar }
}
