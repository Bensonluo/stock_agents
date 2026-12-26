import { LIST_SEPARATORS } from '@/lib/parse'

/** The selection buffer in share terms: 0 to 1, where the backend holds it. */
export const SELECTION_BUFFER_BOUNDS = { min: 0, max: 1, step: 0.05 } as const

export interface SelectionBufferReadout {
  buffer: number
  /** The sleeves the buffer was applied to, as the result names them. */
  strategies: string[]
}

export function isRecord(raw: unknown): raw is Record<string, unknown> {
  return typeof raw === 'object' && raw !== null && !Array.isArray(raw)
}

/**
 * Reads the backtest form's selection buffer. A number from 0 to 1; anything else is the
 * message the form shows in its place.
 */
export function readSelectionBuffer(text: string): number | string {
  const value = Number(text)
  if (!Number.isFinite(value)) return '选股缓冲需为数字。'
  if (value < SELECTION_BUFFER_BOUNDS.min || value > SELECTION_BUFFER_BOUNDS.max) {
    return `选股缓冲需在 ${SELECTION_BUFFER_BOUNDS.min} 到 ${SELECTION_BUFFER_BOUNDS.max} 之间。`
  }
  return value
}

/**
 * Reads the selection buffer a backtest result states. `null` when the result states
 * none, as on a run made with the buffer off or before the buffer existed.
 */
export function readSelectionBufferReadout(raw: unknown): SelectionBufferReadout | null {
  if (!isRecord(raw)) return null
  const { buffer, strategies } = raw
  if (typeof buffer !== 'number' || !(buffer > 0) || buffer > SELECTION_BUFFER_BOUNDS.max) {
    return null
  }
  if (!Array.isArray(strategies) || strategies.length === 0) return null
  if (!strategies.every((name) => typeof name === 'string')) return null
  return { buffer, strategies: strategies as string[] }
}

export const MAX_BUFFER_TRIALS = 4

/**
 * Reads the walk-forward form's list of selection buffers to try, as a comma-separated
 * shares. An empty list is `[]`; anything that is not a share above 0 and at most 1, or
 * more than MAX_BUFFER_TRIALS values, is the message the form shows in its place.
 */
export function readBufferList(text: string): number[] | string {
  // The separators are the ones every list field of the product splits on.
  const parts = text.split(LIST_SEPARATORS).map((part) => part.trim())
  if (parts.every((part) => part === '')) return []
  const values: number[] = []
  for (const part of parts) {
    const value = Number(part)
    if (part === '' || !Number.isFinite(value) || value <= 0 || value > 1) {
      return `每个选股缓冲需大于 0 且不超过 1。`
    }
    if (!values.includes(value)) values.push(value)
  }
  if (values.length > MAX_BUFFER_TRIALS) {
    return `一次滚动前推检验最多尝试 ${MAX_BUFFER_TRIALS} 个选股缓冲。`
  }
  return values
}

/**
 * The candidates a walk-forward request names: each selected candidate once at its own
 * parameters, and once more per buffer to try, as `id@buffer=<share>`.
 */
export function expandCandidates(selected: string[], buffers: number[]): string[] {
  return [...selected, ...buffers.flatMap((buffer) => selected.map((id) => `${id}@buffer=${buffer}`))]
}

/** Mirrors `WalkForwardRequest.candidates` (max_length=16) on the backend. */
export const MAX_WALKFORWARD_CANDIDATES = 16
