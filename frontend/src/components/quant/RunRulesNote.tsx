import { readRunRules, runRulesLines } from '@/lib/run-rules'

interface RunRulesNoteProps {
  /** A backtest's `manifest.config` or a walk-forward's `rules`; either carries the five fields. */
  rules?: unknown
}

/**
 * Restates the order-side rules the run behind a result was held to: the turnover
 * deadband, the minimum trade amount, the cash buffer, and the fit of the target to the
 * equity. They are read from the result itself, not from the form, which may have been
 * edited since. Shown for every result, a run that applied none included, so a result
 * never stands without the rules it was produced under. A `note`, like the disclosures
 * beside it, so it stays findable on its own.
 */
export function RunRulesNote({ rules }: RunRulesNoteProps) {
  const read = readRunRules(rules)
  if (read === null) return null

  const [header, ...lines] = runRulesLines(read)
  return (
    <div
      role="note"
      aria-label="Run rules"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {lines.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
