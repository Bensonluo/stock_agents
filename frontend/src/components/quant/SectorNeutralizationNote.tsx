import type { SectorNeutralizationSummary } from '@/lib/quant-api'

interface SectorNeutralizationNoteProps {
  summary?: SectorNeutralizationSummary | null
}

/** Discloses when small sectors are pooled into a shared reference group during neutralization. */
export function SectorNeutralizationNote({ summary }: SectorNeutralizationNoteProps) {
  if (!summary || summary.pooled_symbol_count <= 0) return null

  const { min_group_size: minSize, symbol_count: total, pooled_symbol_count: pooledCount } = summary
  const allPooled = total > 0 && pooledCount >= total
  const listed = summary.pooled_symbols
  const extraCount = Math.max(0, pooledCount - listed.length)

  return (
    <div
      role="status"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        Sector Neutralization · {pooledCount}/{total} symbols pooled (min group size: {minSize})
      </div>
      <div>
        {allPooled
          ? `Every active symbol sits in a sector with fewer than ${minSize} members, so this run demeans against one shared reference group (market-neutral only).`
          : `${pooledCount} of ${total} symbols sit in sectors with fewer than ${minSize} members and share one reference group instead of their own sector.`}
      </div>
      {listed.length > 0 && (
        <div className="font-mono">
          Pooled: {listed.join(', ')}
          {extraCount > 0 ? ` (+${extraCount} more)` : ''}
        </div>
      )}
    </div>
  )
}
