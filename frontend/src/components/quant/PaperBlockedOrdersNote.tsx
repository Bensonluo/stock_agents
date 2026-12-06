import { paperBlockedOrdersLines, readPaperBlockedOrders } from '@/lib/blocked-orders'

interface PaperBlockedOrdersNoteProps {
  blockedOrders?: unknown
}

/**
 * Lists the orders a paper account's last rebalance laid aside under its minimum trade
 * amount: how many there were, what they were worth together, and each one the reading
 * lists. The reading is the rebalance response's own, taken on the slate its orders were
 * planned from, so it speaks for that rebalance alone. A `note`, like the disclosures
 * beside it.
 */
export function PaperBlockedOrdersNote({ blockedOrders }: PaperBlockedOrdersNoteProps) {
  const lines = paperBlockedOrdersLines(readPaperBlockedOrders(blockedOrders))
  if (lines.length === 0) return null

  const [header, ...rest] = lines
  return (
    <div
      role="note"
      aria-label="Orders held back at the last rebalance"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">{header}</div>
      {rest.map((line) => (
        <div key={line}>{line}</div>
      ))}
    </div>
  )
}
