import { foldConsistencyLine, readFoldConsistency } from '../../lib/fold-consistency'

/** The consistency of a walk-forward's folds; nothing when no fold states a return. */
export function FoldConsistencyNote({ folds }: { folds: unknown }) {
  const reading = readFoldConsistency({ folds })
  if (!reading) return null
  return (
    <p
      role="note"
      aria-label="Fold Consistency"
      className="text-xs text-muted-foreground"
    >
      {foldConsistencyLine(reading)}
    </p>
  )
}
