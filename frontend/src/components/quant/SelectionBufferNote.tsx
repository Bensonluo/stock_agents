import { readSelectionBufferReadout } from '@/lib/selection-buffer'
import { keyAsName, type SleeveNamer } from '@/lib/sleeve-names'

interface SelectionBufferNoteProps {
  /** The `selection_buffer` object of a backtest result, unread. */
  selectionBuffer?: unknown
  /** Reads a sleeve key as its name; a surface without a catalog states the key. */
  nameOf?: SleeveNamer
}

/**
 * Restates the selection buffer a run was made with, read from the result alone: a name
 * a listed sleeve held stayed while it ranked within the band below the cut.
 */
export function SelectionBufferNote({ selectionBuffer, nameOf = keyAsName }: SelectionBufferNoteProps) {
  const readout = readSelectionBufferReadout(selectionBuffer)
  if (!readout) return null

  return (
    <div
      role="status"
      aria-label="选股缓冲"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        {`选股缓冲 · ${Math.round(readout.buffer * 100)}%(${readout.strategies.map(nameOf).join(', ')})`}
      </div>
      <div>
        {`这些策略已持有的股票,名次仍在入选线的 ${Math.round((1 + readout.buffer) * 100)}% 以内就继续持有;空出的名额给未持有股票里排名靠前的。`}
      </div>
    </div>
  )
}
