'use client'

import { useEffect, useState } from 'react'
import { fetchDeviations, type Deviation } from '@/lib/trace-api'

const reasons: Record<string, string> = {
  lot_below_min: '不足整手', min_trade_notional: '低于最小交易金额', cash_short: '现金不足',
  suspended: '停牌', price_limit_up: '涨停限制', price_limit_down: '跌停限制',
  missing_limit_reference: '缺少涨跌幅参考价', t_plus_one_lock: 'T+1 锁定',
  no_open_price: '缺少开盘价', risk_gate: '风控拒绝', manual_intervention: '手动干预',
  unexplained: '原因未明',
}

export function DeviationTable({ rows }: { rows: Deviation[] }) {
  return <section aria-label="持仓差异"><h3>持仓差异</h3>
    {rows.length === 0 ? <p>暂无差异记录</p> : <div className="overflow-x-auto max-w-full"><table><thead><tr><th>代码</th><th>目标权重</th><th>分配股数</th><th>实际持有</th><th>原因</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.symbol}><td>{row.symbol}</td><td>{row.target_weight ?? '—'}</td><td>{row.allocated_shares ?? '—'}</td><td>{row.final_shares ?? '—'}</td><td className="break-words">{row.status === 'pending_review' && '待排查 '}{row.reasons.map((reason) => `${reasons[reason.code] ?? reason.code}：${reason.detail}`).join('；')}</td></tr>)}</tbody></table></div>}
  </section>
}

export function DeviationsView({ accountId }: { accountId: string }) {
  const [rows, setRows] = useState<Deviation[]>([])
  const [error, setError] = useState(false)
  const [pending, setPending] = useState(false)
  const [date, setDate] = useState('')
  useEffect(() => {
    let live = true
    fetchDeviations(accountId, date).then((data) => {
      if (live) { setRows(data.deviations); setPending(data.pending_review) }
    })
      .catch(() => { if (live) setError(true) })
    return () => { live = false }
  }, [accountId, date])
  return error ? <p role="alert">加载持仓差异失败</p> : <>
    <label>查询日期 <input type="date" value={date} onChange={(event) => setDate(event.target.value)} /></label>
    {pending && <p>待排查：运行记录未完整写入。</p>}
    <DeviationTable rows={rows} />
  </>
}
