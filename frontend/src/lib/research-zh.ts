const names: Record<string, string> = {
  active: '观察中', paused: '暂停', archived: '已归档', waiting_disclosure: '等待披露', insufficient_data: '数据不足', basis_conflict: '口径冲突', met: '达到预期', not_met: '未达到预期', expired_unverifiable: '到期无法验证', watched_after_disclosure: '披露后关注，不能作为前瞻验证', snooze: '稍后再看', note: '继续查证', maintain: '维持', revise: '修订', end: '结束', gross_margin: '单季毛利率', quarterly_gross_margin: '单季毛利率', gross_margin_sq: '单季毛利率', available: '可用', manual_only: '仅人工检查', unavailable: '不可用',
  manual_due: '人工到期', complete: '已完成', ambiguous_disclosure_time: '公告只有日期，无法确定当时适用条件',
  not_disclosed: '尚未披露', revision_not_yet_visible: '修订后的数值尚未到披露时间', after_disclosure: '关注晚于披露', period_mismatch: '报告期与条件不一致', not_obtained: '数值尚未取得',
  source_conflict: '来源之间不一致', unit_mismatch: '单位或币种不一致', scope_mismatch: '合并范围不一致', revision_conflict: '修订版本无法对应',
  metric_missing: '缺少指标数值', invalid_metric: '指标或基准值无效', missing_cost: '缺少营业成本', missing_cumulative: '缺少累计报表', non_positive_revenue: '收入不为正', misaligned_period: '累计期间错位',
  provider_error: '数据源出错', provider_not_registered: '数据源未接入', provider_unavailable: '数据源暂不可用', akshare_disabled: '数据源开关未开启',
}
export const researchZh = (key: string | null | undefined) => key ? names[key] ?? key : '未提供'
export const metricExplanation = (metric: string | null | undefined) => metric && ['gross_margin', 'quarterly_gross_margin', 'gross_margin_sq'].includes(metric) ? '还需核对单位售价、单位成本和产品结构' : null
export const reportHref = (thread: string) => `/result?thread_id=${encodeURIComponent(thread)}&mode=${thread.startsWith('react-') ? 'react' : 'pipeline'}`
