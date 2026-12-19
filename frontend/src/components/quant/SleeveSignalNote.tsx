import { readSleevesWithoutSignal, sleeveSignalLines } from '@/lib/sleeve-signals'
import { keyAsName, type SleeveNamer } from '@/lib/sleeve-names'

interface SleeveSignalNoteProps {
  /** The `sleeves` of a backtest result's attribution table, unread. */
  sleeves?: unknown
  /** Reads a sleeve key as its name; a surface without a catalog states the key. */
  nameOf?: SleeveNamer
}

/**
 * States which sleeves named no target at some rebalances and why, read from the result
 * alone: a strategy sits out while the history it is given is shorter than it needs.
 */
export function SleeveSignalNote({ sleeves, nameOf = keyAsName }: SleeveSignalNoteProps) {
  const [header, ...lines] = sleeveSignalLines(readSleevesWithoutSignal(sleeves) ?? [], nameOf)
  if (lines.length === 0) return null

  return (
    <div
      role="note"
      aria-label="没出目标的策略"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {lines.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
