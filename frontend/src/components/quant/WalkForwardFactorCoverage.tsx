import type { QuantCatalog, WalkForwardFold } from '@/lib/quant-api'

/** Coverage is measured on already-preprocessed factors, not raw source completeness. */
export function WalkForwardFactorCoverage({ folds, catalog }: { folds: WalkForwardFold[]; catalog?: QuantCatalog }) {
  const groups = folds.flatMap((fold) =>
    Object.entries(fold.candidate_eligibility ?? {}).flatMap(([candidate, info]) =>
      info.factor_coverage ? [{ fold: fold.fold, candidate, coverage: info.factor_coverage }] : []
    )
  )
  if (!groups.length) return null
  const rows = groups.flatMap(({ fold, candidate, coverage }) =>
    coverage.rows.map((row) => ({ ...row, fold, candidate }))
  ).sort((a, b) => (a.min_ratio ?? Infinity) - (b.min_ratio ?? Infinity) ||
    a.fold - b.fold || a.candidate.localeCompare(b.candidate) || a.factor.localeCompare(b.factor))
  const omittedByServer = groups.reduce((count, group) => count + group.coverage.factors_omitted, 0)
  const omitted = Math.max(0, rows.length - 10) + omittedByServer
  return (
    <details className="rounded-md border border-border px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium">训练期因子覆盖</summary>
      <p className="mt-2 text-muted-foreground">
        每个因子取训练调仓日中最低的一次，分母为当日可交易候选，分子为预处理后有有限数值的标的。
        覆盖不足也可能由样本过少或数值无差异造成，不能直接认定为源数据缺失。
      </p>
      <ul className="mt-2 space-y-1">
        {rows.slice(0, 10).map((row) => {
          const factor = catalog?.factors.find((item) => item.name === row.factor)?.name_zh ?? row.factor
          const strategy = catalog?.strategies.find((item) => item.id === row.strategy)?.name_zh ?? row.strategy
          return (
            <li key={`${row.fold}-${row.candidate}-${row.strategy}-${row.factor}`}>
              第 {row.fold + 1} 折 · {row.candidate} · {strategy} · {factor} ·{' '}
              {row.min_ratio == null ? '无可交易标的，覆盖率无法计算' :
                `${row.min_date} 有效 ${row.min_valid}/${row.min_eligible}（${(row.min_ratio * 100).toFixed(1)}%）`}
              {row.zero_denominator_observations > 0 && ` · ${row.zero_denominator_observations} 次无可交易标的`}
            </li>
          )
        })}
      </ul>
      {omitted > 0 && <p className="text-muted-foreground">另有 {omitted} 条覆盖记录未展开。</p>}
    </details>
  )
}
