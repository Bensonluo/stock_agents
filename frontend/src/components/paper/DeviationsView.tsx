'use client'

import { useEffect, useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { fetchDeviations, type Deviation } from '@/lib/trace-api'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { Button } from '@/components/ui/button'
import { Notice } from '@/components/ui/notice'
import { DatePicker } from '@/components/ui/date-picker'
import { loadErrorZh } from '@/lib/api-error'
import { formatPercent } from '@/lib/format'

const reasons: Record<string, string> = {
  lot_below_min: '不足整手', min_trade_notional: '低于最小交易金额', cash_short: '现金不足',
  suspended: '停牌', price_limit_up: '涨停限制', price_limit_down: '跌停限制',
  missing_limit_reference: '缺少涨跌幅参考价', t_plus_one_lock: 'T+1 锁定',
  no_open_price: '缺少开盘价', risk_gate: '风控拒绝', manual_intervention: '手动干预',
  unexplained: '原因未明', capital_fit: '资金适配', turnover_deadband: '换手死区',
}

// The backend states a reason as a code with an English detail. The code is named above;
// the details it words in a fixed way are restated here by the code they came under, and any
// other detail is shown as the backend stated it.
type Restated = string | ((detail: string, ...groups: string[]) => string)

const DETAIL_READERS: Record<string, ReadonlyArray<[RegExp, Restated]>> = {
  no_open_price: [[/^No execution price supplied$/, '当天没有可用的成交价，没有下单。']],
  lot_below_min: [
    [/^Lot size (\d+)$/, '不足一手（每手 $1 股），没有下单。'],
    [/^Rounded to lot size (\d+)$/, '按整手取整，不足一手的零头没有买（每手 $1 股）。'],
  ],
  cash_short: [
    [
      /^Target cut to ([\d.eE+-]+) by the cash buffer ([\d.eE+-]+)$/,
      // The wire states both as shares; the reader meets them as percentages.
      (_detail, kept, buffer) =>
        `为现金缓冲（${formatPercent(Number(buffer))}）留出资金后，这只股票的目标仓位只到 ${formatPercent(Number(kept))}。`,
    ],
  ],
  // A manual rebalance is named by its id; the date in it is what tells the reader which one.
  manual_intervention: [[/^(reb-\d{4}-\d{2}-\d{2})$/, '由这次手动调仓改动：$1']],
}

function detailZh(code: string, detail: string): string {
  for (const [pattern, text] of DETAIL_READERS[code] ?? []) {
    const match = pattern.exec(detail)
    if (match === null) continue
    return typeof text === 'string' ? text.replace('$1', match[1] ?? '') : text(detail, ...(match.slice(1) as string[]))
  }
  return detail
}

// The wire states a weight as a share (0.25); a reader meets it as a percentage.
const weightReading = (weight: string | null) => (weight == null || weight === '' ? '—' : formatPercent(Number(weight)))

export function DeviationTable({ rows }: { rows: Deviation[] }) {
  return <section aria-label="持仓差异" className="min-w-0 rounded-lg border bg-card p-3 text-sm"><h3 className="mb-2 font-semibold">持仓差异</h3>
    {rows.length === 0 ? <p>暂无差异记录</p> : <ScrollRegion className="overflow-x-auto max-w-full"><table className="w-full text-left text-sm [&_td]:px-2 [&_td]:py-2 [&_th]:whitespace-nowrap [&_th]:bg-muted [&_th]:px-2 [&_th]:py-2"><thead><tr><th scope="col">代码</th><th scope="col">目标权重</th><th scope="col">分配股数</th><th scope="col">实际持有</th><th scope="col">原因</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.symbol}><td>{row.symbol}</td><td>{weightReading(row.target_weight)}</td><td>{row.allocated_shares ?? '—'}</td><td>{row.final_shares ?? '—'}</td><td className="min-w-[14rem]">{row.status === 'pending_review' && <span className="mr-1 text-amber-700">待排查</span>}
          {row.reasons.length === 0 && '—'}
          {row.reasons.map((reason, index) => <div key={`${reason.code}-${index}`}>
            <span>{reasons[reason.code] ?? reason.code}</span>
            {reason.detail && <span className="block text-xs text-muted-foreground">{detailZh(reason.code, reason.detail)}</span>}
          </div>)}
        </td></tr>)}</tbody>
    </table></ScrollRegion>}
  </section>
}

export function DeviationsView({ accountId }: { accountId: string }) {
  const [rows, setRows] = useState<Deviation[]>([])
  const [error, setError] = useState<string | null>(null)
  const [reached, setReached] = useState(false)
  const [pending, setPending] = useState(false)
  const [date, setDate] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    setError(null)
    fetchDeviations(accountId, date).then((data) => {
      if (live) { setRows(data.deviations); setPending(data.pending_review); setReached(true) }
    })
      .catch((e) => { if (live) setError(loadErrorZh(e, '加载持仓差异失败')) })
    return () => { live = false }
  }, [accountId, date, attempt])
  if (error && !reached) {
    return <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => setAttempt((n) => n + 1)}><RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />重试</Button>}>{error}</Notice>
  }
  // The first read is still on its way: an empty list is not stated yet.
  if (!reached) return <section aria-label="持仓差异" className="min-w-0 rounded-lg border bg-card p-3 text-sm"><h3 className="mb-2 font-semibold">持仓差异</h3><p role="status">正在读取…</p></section>
  return <>
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span>查询日期</span>
      <DatePicker aria-label="查询日期" value={date} onChange={setDate} clearable />
      <span className="text-xs text-muted-foreground">留空读最新一次</span>
    </div>
    {pending && <p>待排查：运行记录未完整写入。</p>}
    <DeviationTable rows={rows} />
  </>
}
