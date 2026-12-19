// The note for the two totals a backtest ends on: the target and the book.

import { endOfRunLines, readEndOfRun } from '@/lib/end-of-run'

interface EndOfRunNoteProps {
  /** The backtest result, unread. */
  result: unknown
}

/**
 * States the run's target and the book it held apart. A `note`, as the notes beside
 * it are. Nothing is shown while the result states no target, or the two are close.
 */
export function EndOfRunNote({ result }: EndOfRunNoteProps) {
  const reading = readEndOfRun(result)
  if (reading === null) return null
  const [title, ...rest] = endOfRunLines(reading)
  return (
    <div
      role="note"
      aria-label="End of run"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{title}</div>
      <div>{rest.join(' ')}</div>
    </div>
  )
}
