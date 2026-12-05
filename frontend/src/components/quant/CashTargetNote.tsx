import { cashTargetLines, readLotFit } from '@/lib/lot-fit'

interface CashTargetNoteProps {
  lotFit?: unknown
}

/**
 * States how many of a backtest's rebalances had a target of cash alone, so that a
 * return over the whole run is read knowing part of it was spent out of the market.
 * The engine records only that no name carried a target weight, not why: a strategy
 * still warming up and a risk overlay both leave the same mark.
 */
export function CashTargetNote({ lotFit }: CashTargetNoteProps) {
  const summary = readLotFit(lotFit)
  if (!summary) return null

  const [header, ...lines] = cashTargetLines(summary)
  if (lines.length === 0) return null

  return (
    <div
      role="note"
      aria-label="All-cash targets"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {lines.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
