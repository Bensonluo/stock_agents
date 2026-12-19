import { readWalkForwardCadence, walkForwardCadenceLine } from '@/lib/walkforward-cadence'

interface WalkForwardCadenceNoteProps {
  result: unknown
}

/**
 * The cadence every fold of a walk-forward ran at, as its result states it. A result
 * that states none shows nothing.
 */
export function WalkForwardCadenceNote({ result }: WalkForwardCadenceNoteProps) {
  const cadence = readWalkForwardCadence(result)
  if (!cadence) return null
  return (
    <div role="note" aria-label="Rebalance cadence" className="text-xs text-muted-foreground">
      {walkForwardCadenceLine(cadence)}
    </div>
  )
}
