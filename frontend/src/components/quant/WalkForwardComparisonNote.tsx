import type { WalkForwardResponse } from '@/lib/quant-api'

/** Explains what the stitched path compares and why a benchmark may be absent. */
export function WalkForwardComparisonNote({ status }: {
  status?: WalkForwardResponse['oos_benchmark_status']
}) {
  return (
    <div role="note" aria-label="样本外比较范围" className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm text-muted-foreground space-y-1">
      <p>曲线只拼接各折实际检验的样本外日期，隔离和禁运期间不计收益。曲线起点为首个测试日之前的初始资金，不是额外的测试收益。每折可能选出不同策略，拼接结果没有计入策略之间切换持仓的额外成本，也不代表连续模拟账户收益。</p>
      {status === 'incomplete_prices' && <p>基准无法比较：样本外日期的基准当日收盘价或前一交易日收盘价缺失或无效。</p>}
      {status === 'not_provided' && <p>未提供基准或基准数据未加载，本次不显示基准比较。</p>}
      {status === 'no_test_periods' && <p>没有可用于比较的样本外检验区间。</p>}
      {status === 'available' && <p>基准按相同的样本外日期计算，包含各折首日收益。</p>}
    </div>
  )
}
