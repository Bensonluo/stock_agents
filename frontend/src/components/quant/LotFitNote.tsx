import { lotFitLines, lotFitRun, lotsHeldNamesBack, readLotFit } from '@/lib/lot-fit'

interface LotFitNoteProps {
  lotFit?: unknown
  manifest?: unknown
}

/**
 * States what whole lots kept out of the book a backtest held: how many target names
 * were below one lot, the share of equity that left in cash, and the equity at which
 * lots would have kept little of the target out. The lot size and the starting capital
 * are read from the run's manifest, not from the form, which may have been edited since.
 * A `note`, like the disclosures beside it, so each stays findable on its own.
 */
export function LotFitNote({ lotFit, manifest }: LotFitNoteProps) {
  const summary = readLotFit(lotFit)
  if (!summary || !lotsHeldNamesBack(summary)) return null

  const [header, ...lines] = lotFitLines(summary, lotFitRun(manifest))
  return (
    <div
      role="note"
      aria-label="Lot fit"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {lines.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
