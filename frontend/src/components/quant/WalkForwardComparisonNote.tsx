import type { WalkForwardResponse } from '@/lib/quant-api'

const exchanges: Record<string, string> = { XNYS: '纽交所', XSHG: '上交所' }

/** Explains what the stitched path compares and why a benchmark may be absent. */
export function calendarLabel(coverage: WalkForwardResponse['oos_benchmark_coverage']) {
  if (!coverage) return '未提供日历信息'
  if (coverage.calendar_basis === 'exchange_calendar') {
    const exchange = coverage.calendar_exchange ? `${exchanges[coverage.calendar_exchange] ?? coverage.calendar_exchange} · ` : ''
    return `交易日历（${exchange}exchange_calendars ${coverage.calendar_version ?? '版本未知'}）`
  }
  if (coverage.calendar_basis === 'panel_dates') return '面板日期（未核验）'
  return '基准自身收盘日（未核验）'
}

const reasons: Record<string, string> = {
  missing_previous_close: '缺少前一交易日收盘价',
  missing_close: '缺少当日收盘价',
  priced_outside_calendar: '收盘价日期不在交易日历中',
}

/** A missing-date reason in Chinese; one the page does not name is shown as stated. */
export const benchmarkMissingZh = (reason: string): string => reasons[reason] ?? reason

export function WalkForwardComparisonNote({ status, coverage }: {
  status?: WalkForwardResponse['oos_benchmark_status']
  coverage?: WalkForwardResponse['oos_benchmark_coverage']
}) {
  return (
    <div role="note" aria-label="样本外比较范围" className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm text-muted-foreground space-y-1">
      <p>曲线只拼接各折实际检验的样本外日期，隔离和禁运期间不计收益。曲线起点为首个测试日之前的初始资金，不是额外的测试收益。每折可能选出不同策略，拼接结果没有计入策略之间切换持仓的额外成本，也不代表连续模拟账户收益。</p>
      <p>每折从空仓开始：即使不是例行调仓日，也在首个测试日前收盘额外生成首个目标，并按下单规则在测试首日开盘尝试成交、计入成本；缺少开盘价时不假定已持仓。</p>
      <p>策略生成下一次目标时参考的是上次目标权重，不是订单实际成交后的持仓；拒单可能使两者不同。</p>
      <p>日线没有开盘成交量和实时停牌状态：有效开盘价仅作为可能成交的代理，可能高估成交。A 股用前一面板日收盘和开盘价近似判断板价；特殊板块、ST、除权和临时停牌可能不适用，缺前收时拒单。测试期的空仓原因按数据不足、主动空仓和未成交分列，见下方“测试期空仓原因”。</p>
      <p>基准日历：{calendarLabel(coverage)}</p>
      {status === 'incomplete_prices' && <div>
        <p>基准无法比较：样本外日期的基准当日收盘价或前一交易日收盘价缺失或无效。</p>
        {coverage && <>
          <p>受影响的折：{coverage.folds_affected.length ? coverage.folds_affected.join('、') : '未确定'}</p>
          <ul>{coverage.missing.map((row) => <li key={`${row.date}-${row.reason}`}>{row.date}：{reasons[row.reason] ?? row.reason}{row.previous_session ? `（前一交易日 ${row.previous_session}）` : ''}</li>)}</ul>
          {coverage.missing_omitted > 0 && <p>另有 {coverage.missing_omitted} 条未列出。</p>}
        </>}
      </div>}
      {status === 'not_provided' && <p>未提供基准或基准数据未加载，本次不显示基准比较。</p>}
      {status === 'no_test_periods' && <p>没有可用于比较的样本外检验区间。</p>}
      {status === 'available' && <p>基准按相同的样本外日期计算，包含各折首日收益。</p>}
    </div>
  )
}
