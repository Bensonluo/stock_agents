import { capitalFitLines, paperCapitalFitLines, readCapitalFit, readPaperCapitalFit } from '@/lib/capital-fit'
import { lotFitRun } from '@/lib/lot-fit'

interface CapitalFitNoteProps {
  capitalFit?: unknown
  manifest?: unknown
}

/**
 * States what the capital fit did to the targets of a backtest that used it: how many
 * target names were kept, what they carried of the target's weight, and the cap on one
 * kept name. The lot size is the run's own, read from its manifest, not from the form,
 * which may have been edited since. A `note`, like the disclosures beside it, so each
 * stays findable on its own.
 */
export function CapitalFitNote({ capitalFit, manifest }: CapitalFitNoteProps) {
  const summary = readCapitalFit(capitalFit)
  if (summary === null) return null

  const lines = capitalFitLines(summary, lotFitRun(manifest))
  if (lines.length === 0) return null

  const [header, ...rest] = lines
  return <Note label="Capital fit" header={header} lines={rest} />
}

/**
 * The same note on a paper account's last rebalance. The reading is the rebalance
 * response's own, taken on the target its orders were planned from, so it speaks
 * for that rebalance alone.
 */
export function PaperCapitalFitNote({ capitalFit }: { capitalFit?: unknown }) {
  const lines = paperCapitalFitLines(readPaperCapitalFit(capitalFit))
  if (lines.length === 0) return null

  const [header, ...rest] = lines
  return <Note label="Capital fit at the last rebalance" header={header} lines={rest} />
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
