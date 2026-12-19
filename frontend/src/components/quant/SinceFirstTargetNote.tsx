// The note for the run read again from the bar its sleeves first named a target.

import { readSinceFirstTarget, sinceFirstTargetLines } from '@/lib/since-first-target'

interface SinceFirstTargetNoteProps {
  /** The backtest result, unread. */
  result: unknown
}

/**
 * States how the run went from its first target on, beside the figures of the
 * whole run, which open with every sleeve warming up in cash. Nothing is shown
 * while the result states no such reading.
 */
export function SinceFirstTargetNote({ result }: SinceFirstTargetNoteProps) {
  const reading = readSinceFirstTarget(result)
  if (reading === null) return null
  const [title, ...rest] = sinceFirstTargetLines(reading)
  return (
    <div
      role="note"
      aria-label="Since the first target"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{title}</div>
      <div>{rest.join(' ')}</div>
    </div>
  )
}
