import { paperLotFitLines, readPaperLotFit } from '@/lib/lot-fit'

interface PaperLotFitNoteProps {
  lotFit?: unknown
}

/**
 * States what whole lots kept out of the book at a paper account's last rebalance: how
 * many target names were below one lot, the share of equity that left in cash, and the
 * equity at which lots would have kept little of the target out. The reading is the
 * rebalance response's own, taken on the target its orders were planned from, so it
 * speaks for that rebalance alone. A `note`, like the backtest's disclosure.
 */
export function PaperLotFitNote({ lotFit }: PaperLotFitNoteProps) {
  const lines = paperLotFitLines(readPaperLotFit(lotFit))
  if (lines.length === 0) return null

  const [header, ...rest] = lines
  return (
    <div
      role="note"
      aria-label="Lot fit at the last rebalance"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {rest.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
