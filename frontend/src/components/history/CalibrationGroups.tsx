import type { ConfidenceCalibrationGroupsResponse } from '@/lib/utils'
import { formatStat } from '@/lib/format'

const SOURCE_NAMES: Record<string, string> = {
  react: '智能体研究',
  pipeline: '分析流水线',
  daily: '自动研究',
  unknown: '来源未记录',
}

const REASONS: Record<string, string> = {
  malformed_result: '记录格式无法读取',
  missing_or_conflicting_decisions: '判断缺失或与报告冲突',
  no_directional_action: '没有方向性判断',
  unknown_action: '无法识别的动作',
  missing_or_invalid_strength: '缺少有效信号强度',
  invalid_composite_score: '综合分无效',
  missing_record_date: '缺少研究日期',
  missing_or_unusable_price_history: '行情缺失或不能用于回放',
  conflicting_decision: '判断与报告冲突',
}

const CLAIM_REASONS: Record<string, string> = {
  no_directional_action: '没有方向性判断',
  unknown_action: '无法识别的动作',
  missing_or_invalid_strength: '缺少有效信号强度',
  invalid_composite_score: '综合分无效',
  missing_record_date: '缺少研究日期',
  duplicate_record: '来自重复记录',
  duplicate_claim: '与其他记录中的判断重复',
  missing_or_unusable_price_history: '行情缺失或不能用于回放',
  conflicting_decision: '判断与报告冲突',
}

export function CalibrationGroups({ data }: { data: ConfidenceCalibrationGroupsResponse }) {
  return (
    <section aria-label="按来源和公式版本分组" className="space-y-2 border-t pt-3">
      <h3 className="text-sm font-semibold">按来源和公式版本分组</h3>
      <p className="text-xs text-muted-foreground">
        当前是旧版研究回放，以任务创建日期取价，不能证明判断公布后的可交易收益。
        未知版本单独列出，组内仍可能包含不同的历史公式。
      </p>
      {data.groups.length === 0 ? (
        <p className="text-sm text-muted-foreground">暂无可分组的历史记录。</p>
      ) : data.groups.map((group) => (
        <div className="rounded-md border p-3 space-y-2" key={JSON.stringify([group.source, group.formula_version])}>
          <div className="text-sm font-medium">
            {SOURCE_NAMES[group.source] ?? '来源未记录'} · {group.formula_version_known && group.formula_version
              ? `公式版本 ${group.formula_version}`
              : '公式版本未记录'}
          </div>
          <p className="text-xs text-muted-foreground">
            检查 {group.records_examined} 条记录 · 已评估 {group.runs_evaluated} 条
            · 待成熟 {group.runs_pending_maturity} 条 · 跳过 {group.runs_skipped} 条
            · 重复 {group.runs_duplicate ?? 0} 条
          </p>
          <p className="text-xs text-muted-foreground">
            已评估 {group.predictions ?? 0} 个标的判断
            {group.status === 'ok' && typeof group.brier_score === 'number'
              ? ` · Brier 分 ${formatStat(group.brier_score)}`
              : ' · 历史不足以计算 Brier 分'}
          </p>
          {Object.entries(group.runs_skipped_reasons ?? {}).some(([, count]) => count > 0) && (
            <ul className="text-xs text-muted-foreground space-y-1" aria-label="记录排除原因">
              {Object.entries(group.runs_skipped_reasons ?? {})
                .filter(([, count]) => count > 0)
                .map(([reason, count]) => (
                  <li key={reason}>{REASONS[reason] ?? '其他原因'} · {count} 条</li>
                ))}
            </ul>
          )}
          {group.reconciliation && (
            <p className="text-xs text-muted-foreground">
              计入 {group.reconciliation.counted} + 待成熟 {group.reconciliation.pending_maturity} + 排除 {group.reconciliation.excluded} = 去重后候选 {group.reconciliation.candidates}
              {!group.reconciliation.balanced && ' · 数量未对平'}
            </p>
          )}
          {group.claim_counts && (
            <div className="text-xs text-muted-foreground space-y-1" aria-label="判断条目统计">
              <p>
                判断条目 {group.claim_counts.examined ?? 0} 个 · 已评估 {group.claim_counts.evaluated ?? 0} 个
                · 待成熟 {group.claim_counts.pending_maturity ?? 0} 个
              </p>
              {Object.entries(CLAIM_REASONS)
                .filter(([key]) => (group.claim_counts?.[key] ?? 0) > 0)
                .map(([key, label]) => (
                  <p key={key}>{label} · {group.claim_counts?.[key]} 个判断</p>
                ))}
              <p>同一记录可同时包含已评估、待成熟和缺数据的判断。无法读取或未包含判断的记录只计入记录原因。</p>
            </div>
          )}
          <p className="text-xs text-muted-foreground">
            同一来源、公式版本和研究日期中，标的、动作与信号强度相同的判断只统计一次。
            研究日期采用旧版任务创建日期口径。
          </p>
        </div>
      ))}
    </section>
  )
}
