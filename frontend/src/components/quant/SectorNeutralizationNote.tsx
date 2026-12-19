import type { SectorNeutralizationSummary } from '@/lib/quant-api'

interface SectorNeutralizationNoteProps {
  summary?: SectorNeutralizationSummary | null
}

/**
 * Discloses when small sectors are pooled into a shared reference group during neutralization,
 * in Chinese: how many symbols, why, and which ones.
 */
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
        行业中性 · {pooledCount}/{total} 只并入并组(每组最少 {minSize} 只)
      </div>
      <div>
        {allPooled
          ? `每只活跃股票所在行业都不到 ${minSize} 只,所以这次运行只按一个共用参照组做中性化(只做了市场中性)。`
          : `${total} 只股票里有 ${pooledCount} 只所在行业不到 ${minSize} 只,它们共用一个参照组,而不是各自按所在行业中性化。`}
      </div>
      {listed.length > 0 && (
        <div className="font-mono">
          并入并组:{listed.join(', ')}
          {extraCount > 0 ? `(另有 ${extraCount} 只)` : ''}
        </div>
      )}
    </div>
  )
}
