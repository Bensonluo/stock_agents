import type { QuantMembershipMeta } from '@/lib/quant-api'
import { readSectorMissingReason } from '@/lib/quant-universe-types'

interface IndexMembershipNoteProps {
  membership?: QuantMembershipMeta | null
}

/**
 * States where the members of an index universe came from, and that the list is the latest
 * published one rather than point-in-time. A `note`, not a `status`: the two notes beside it
 * already use that role, and each has to stay findable on its own.
 */
export function IndexMembershipNote({ membership }: IndexMembershipNoteProps) {
  if (!membership) return null

  return (
    <div
      role="note"
      aria-label="指数成分股"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        指数股票池 · {membership.members} 只成分股 · 指数 {membership.index_code} · 名单日期{' '}
        {membership.as_of ?? '未公布'}
      </div>
      <div>{sectorLine(membership)}</div>
      {membership.point_in_time === false && (
        <div className="font-medium text-amber-700">
          此次使用最新公布的成分和行业分类回看历史，后来加入的股票也被当作过去的成分，可能使回测偏乐观（幸存者偏差）。
        </div>
      )}
      <div>{membership.caveat}</div>
      {membership.members_stale && (
        <div>
          成分股名单未能刷新({membership.stale_reason}); 使用的副本已是 {membership.cache_age_hours} 小时前的。
        </div>
      )}
      {membership.sectors_stale && (
        <div>
          行业分类未能刷新({membership.sector_stale_reason})。
        </div>
      )}
    </div>
  )
}

function sectorLine(membership: QuantMembershipMeta): string {
  if (membership.sector_source === null || membership.sector_coverage === null) {
    const reason = readSectorMissingReason(membership)
    return reason === null
      ? '没有可用的行业分类。'
      : `没有可用的行业分类(${reason})。`
  }
  return (
    `行业分类:${Math.round(membership.sector_coverage * 100)}% 的成分股有分类,` +
    `共 ${membership.sector_count} 个行业。`
  )
}
