import type { WalkForwardFold } from '@/lib/quant-api'

const reasons: Record<string, string> = {
  insufficient_history: '历史长度不足',
  missing_fundamentals: '缺少基本面数据',
  no_valid_scores: '没有可用因子评分',
  insufficient_return_history: '收益历史不足',
  no_tradable_assets: '没有可交易标的',
  no_oversold_uptrend_pullbacks: '没有符合条件的超卖回调',
  negative_absolute_momentum: '绝对动量未为正',
  suspended: '停牌或开盘价不可用',
  missing_open: '开盘价缺失',
  limit_up: '涨停',
  limit_down: '跌停',
  missing_limit_reference: '缺少前收',
}

function reason(value: string | null): string {
  return value === null ? '原因未说明' : reasons[value] ?? value
}

export function testCashNotes(folds: WalkForwardFold[]): Array<{ label: string; value: string }> {
  return folds.flatMap((fold) => {
    const cash = fold.test_cash
    if (!cash) return []
    const first = (item: typeof cash.first_missing_data) => item ? `（首次 ${item.date} · ${item.sleeve} · ${reason(item.reason)}）` : ''
    const blocked = cash.blocked_orders.first
    const parts = [
      `调仓 ${cash.rebalances} 次`,
      `全组合空仓 ${cash.book_cash_rebalances} 次`,
      `数据不足空仓 ${cash.counts.missing_data} 次${first(cash.first_missing_data)}`,
      `主动空仓 ${cash.counts.active_cash} 次${first(cash.first_active_cash)}`,
      `无可交易标的空仓 ${cash.counts.untradable} 次${first(cash.first_untradable)}`,
      `原因未知空仓 ${cash.counts.unknown} 次${first(cash.first_unknown)}`,
      `无法成交 ${cash.blocked_orders.count} 笔${blocked ? `（首次 ${blocked.date} · ${blocked.symbol} · ${reason(blocked.reason)}）` : ''}`,
    ]
    return [{ label: `测试期空仓原因 · 第 ${fold.fold + 1} 折`, value: parts.join('；') }]
  })
}

export function WalkForwardTestCashNote({ folds }: { folds: WalkForwardFold[] }) {
  const notes = testCashNotes(folds)
  if (!notes.length) return null
  return (
    <div role="note" aria-label="测试期空仓原因" className="rounded-md border p-3 text-sm">
      <p className="font-semibold">测试期空仓原因</p>
      <p>全组合空仓按调仓日期计，各原因按策略袖套的调仓信号计；未成交按笔数计，缺开盘价按目标权重推断，并非实际订单。</p>
      <p>每折测试前可能在非例行调仓日生成初始目标。开盘价只是成交代理，无法确认实际开盘量、停牌、特殊板或除权限价；未计跨折平仓和切换成本，后续信号参考上次目标而非实际成交持仓。普通组合回测仍采用原日线口径，前推改动不代表全系统无前视。</p>
      <ul>{notes.map((note) => <li key={note.label}>{note.label.slice('测试期空仓原因 · '.length)} · {note.value}</li>)}</ul>
    </div>
  )
}
