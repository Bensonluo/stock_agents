import { readSelectionBufferReadout } from '@/lib/selection-buffer'

interface SelectionBufferNoteProps {
  /** The `selection_buffer` object of a backtest result, unread. */
  selectionBuffer?: unknown
}

/**
 * Restates the selection buffer a run was made with, read from the result alone: a name
 * a listed sleeve held stayed while it ranked within the band below the cut.
 */
export function SelectionBufferNote({ selectionBuffer }: SelectionBufferNoteProps) {
  const readout = readSelectionBufferReadout(selectionBuffer)
  if (!readout) return null

  return (
    <div
      role="status"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        Selection Buffer · {Math.round(readout.buffer * 100)}% ({readout.strategies.join(', ')})
      </div>
      <div>
        {`A name one of these sleeves held stayed in it while it ranked within ${Math.round((1 + readout.buffer) * 100)}% of the cut; the places left went to the top names not held.`}
      </div>
    </div>
  )
}
