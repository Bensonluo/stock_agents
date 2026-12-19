import type { QuantDataMeta } from './quant-api'

/** Metadata accompanies exported metrics so their limitations travel with them. */
export function researchDataDisclosure(meta: QuantDataMeta): Array<{ label: string; value: string }> {
  const rows = [
    { label: '行情面板范围', value: meta.start && meta.end ? `${meta.start} 至 ${meta.end}` : '未提供完整日期' },
    { label: '行情覆盖', value: `加载 ${meta.loaded_symbols.length} 只，未加载 ${meta.failed_symbols.length} 只；整体日期不代表每只股票每天都有数据` },
  ]
  const membership = meta.membership
  if (meta.unpriced_tail_bars) {
    const tail = meta.unpriced_tail_bars
    rows.push({ label: '末端缺价', value: `${tail.names} 只股票共 ${tail.bars} 根未定价行情已移除，最近 ${tail.last}` })
  }
  if (membership) {
    rows.push({ label: '指数代码', value: membership.index_code })
    rows.push({ label: '指数名单日期', value: membership.as_of ?? '未公布' })
    rows.push({ label: '行业分类覆盖', value: membership.sector_coverage == null ? '不可用' : `${Math.round(membership.sector_coverage * 100)}%` })
    if (membership.members_stale) {
      rows.push({ label: '名单状态', value: '名单未能刷新，使用缓存副本' })
    }
    if (membership.sectors_stale) {
      rows.push({ label: '行业状态', value: '行业分类未能刷新，使用缓存副本' })
    }
    if (membership.point_in_time === false) {
      rows.push({ label: '成分与行业限制', value: '使用最新公布名单回看历史，可能高估表现（幸存者偏差）' })
    }
  }
  if (meta.fundamentals?.enabled) {
    const f = meta.fundamentals
    rows.push({ label: '财报覆盖', value: `${f.loaded_symbols.length}/${meta.loaded_symbols.length} 只，公告日后 ${f.pit_lag_days} 天可见` })
    rows.push({ label: '市值覆盖', value: `${f.market_caps_symbols.length}/${meta.loaded_symbols.length} 只` })
    rows.push({ label: '财报重述', value: f.restatement_caveat })
  }
  return rows
}
