const labels: Record<string, string> = {
  review: '复查记录', ambiguous_disclosure_time: '公告只有日期，无法确定当时适用条件',
  system_judgment: '系统原判断', adopted: '用户采纳的理由', counter_evidence: '未采纳的反例', revision: '后续修订', check: '自动检查',
  available: '可核对', unavailable: '暂无法核对', not_applicable: '不适用', met: '预期达到', not_met: '预期未达',
  ok: '正常',
  direction_not_confirmed: '未确认方向', claims_non_directional: '中性判断不评估方向', pending_maturity: '观察期尚未结束',
  excluded_source_unavailable: '行情尚未接入', benchmark_not_connected: '基准尚未接入', benchmark_incomparable: '基准与行情口径不一致',
  plan_not_linked: '未关联方案', plan_experiment_not_available: '方案版本没有自己的实验结果', account_not_linked: '尚未关联模拟账户',
  revised_rule_not_evaluated: '修订后的条件尚未核对', in_sample: '样本内', out_of_sample: '样本外', unknown: '范围未知',
}
export const reviewZh = (value: string | null | undefined) => value ? (labels[value] ?? value) : '未提供'
