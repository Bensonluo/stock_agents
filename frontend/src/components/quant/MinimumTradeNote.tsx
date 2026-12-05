import {
  minimumHeldNamesBack,
  minimumTradeLines,
  paperMinimumTradeLines,
  readLotFit,
  readPaperLotFit,
} from '@/lib/lot-fit'

interface LotFitNoteProps {
  lotFit?: unknown
}

/**
 * States what a minimum trade amount kept out of the book a backtest held: how many
 * target names had lots worth less than the minimum, and the share of equity that
 * left in cash. The amount is the one the run's last reading was taken under, not
 * the one the form holds now, which may have been edited since. A `note`, like the
 * disclosures beside it, so each stays findable on its own.
 */
export function MinimumTradeNote({ lotFit }: LotFitNoteProps) {
  const summary = readLotFit(lotFit)
  if (!summary || !minimumHeldNamesBack(summary)) return null

  const [header, ...lines] = minimumTradeLines(summary)
  return <Note label="Minimum trade amount" header={header} lines={lines} />
}

/**
 * The same note on a paper account's last rebalance. The reading is the rebalance
 * response's own, taken on the target its orders were planned from, so it speaks
 * for that rebalance alone.
 */
export function PaperMinimumTradeNote({ lotFit }: LotFitNoteProps) {
  const lines = paperMinimumTradeLines(readPaperLotFit(lotFit))
  if (lines.length === 0) return null

  const [header, ...rest] = lines
  return <Note label="Minimum trade amount at the last rebalance" header={header} lines={rest} />
}

/** A disclosure's first line set in the foreground, the lines under it in the page's voice. */
function Note({ label, header, lines }: { label: string; header: string; lines: string[] }) {
  return (
    <div
      role="note"
      aria-label={label}
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {lines.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
