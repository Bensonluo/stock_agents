// The note for the bars a load left out because they carry no price.

import { readUnpricedTail, unpricedTailLines } from '@/lib/unpriced-tail'

interface UnpricedTailNoteProps {
  tail?: unknown
}

/**
 * States that the source ended some histories with a bar that has no price, and that
 * the load left those bars out. A `note`, as the notes beside it are, each findable on
 * its own. Nothing is shown when the load states nothing.
 */
export function UnpricedTailNote({ tail }: UnpricedTailNoteProps) {
  const reading = readUnpricedTail(tail)
  if (reading === null) return null
  const [title, ...rest] = unpricedTailLines(reading)
  return (
    <div
      role="note"
      aria-label="Unpriced tail bars"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{title}</div>
      <div>{rest.join(' ')}</div>
    </div>
  )
}
