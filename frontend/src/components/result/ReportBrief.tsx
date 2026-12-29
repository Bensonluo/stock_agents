'use client'

import { requestKey } from '@/lib/request-key'
import Link from 'next/link'
import { useRef, useState } from 'react'
import { fetchOrUnreachable } from '@/lib/api-error'
import { statusZh } from '@/lib/status'
import { runLive, monitorHref } from '@/lib/result-mode'
import { ReportComparison } from '@/components/tracking/ReportComparison'
import { PeerComparison } from '@/components/comparison/PeerComparison'
import { type Evidence, type Reading, type ReadingItem, retryHref, quotePrice } from './report-reading'

const gaps: Record<string, string> = {
  missing_quote: '价格或截止日期缺失', missing_evidence: '缺少逐项证据', conflict: '来源冲突，无法确认',
  untraceable: '证据不可追溯', unknown_currency: '币种未确认',
}
const names: Record<string, string> = {
  gross_margin_sq: '单季毛利率', gross_margin: '毛利率', debt_ratio: '负债率', pe_ratio: '市盈率',
  revenue_growth: '收入增速', max_drawdown: '最大回撤', volatility: '波动率', beta: '贝塔系数',
}
const audits = { pass: '通过', warnings: '有警告', blocked: '审计阻断，仅供回看', unknown: '未核验' }

export function RunState({ threadId, status, reason, symbols, query }: {
  threadId: string; status: string; reason?: string; symbols?: string[] | null; query?: string | null
}) {
  return <main className="mx-auto max-w-xl space-y-4 p-6">
    <h1 className="text-xl font-semibold">研究状态 · {statusZh(status)}</h1>
    <p>{symbols?.join('、')} {query}</p>
    {runLive(status)
      ? <Link className="underline" href={monitorHref(threadId)}>查看进度</Link>
      : <>
        <p className="break-words" role="alert">{reason || '未收到可确认的研究结果。'}</p>
        <Link className="underline" href={retryHref(symbols, query)}>带原问题返回研究表单</Link>
      </>}
  </main>
}

function answer(query: string, item: ReadingItem) {
  const en = !!query && !/[\u3400-\u9fff]/.test(query)
  if (item.audit === 'blocked') {
    return { evidence: [], text: en ? 'The evidence failed review. No assessment is available.' : '关键证据受限，暂无法判断。' }
  }
  const facts = (pattern: RegExp) => item.evidence.filter(e => pattern.test(e.metric))
    .sort((a, b) => b.as_of.localeCompare(a.as_of)).slice(0, 3)
  if (/风险|回撤|负债|risk|drawdown/i.test(query)) {
    const evidence = facts(/risk|drawdown|volatility|debt|var_|beta/)
    const debt = evidence.some(e => /debt/.test(e.metric))
    const text = !evidence.length ? (en ? 'The archive cannot quantify the principal risk.' : '报告缺少可核验的风险指标，无法判断主要风险的幅度。')
      : debt ? (en ? 'Debt can amplify pressure if cash flow weakens.' : '需关注负债压力。现金流走弱时，偿债负担会压缩经营余地。')
      : (en ? 'Past price fluctuations indicate exposure to drawdowns, not a future loss estimate.' : '需关注价格波动带来的回撤风险。历史波动无法预测未来损失。')
    return { evidence, text }
  }
  if (/增长|营收|提价|销量|growth|revenue/i.test(query)) {
    const evidence = facts(/revenue_growth|sales_growth|revenue_by_segment/)
    const growth = evidence.find(e => e.metric.includes('growth'))
    const text = growth ? (en ? 'Revenue ' + (growth.value > 0 ? 'rose' : growth.value < 0 ? 'fell' : 'was flat') + '. The reported rate alone cannot separate price from volume.'
      : '收入' + (growth.value > 0 ? '增加' : growth.value < 0 ? '下降' : '持平') + '。仅凭收入增速无法判断提价与销量各自的贡献。')
      : (en ? 'No verifiable revenue growth data.' : '缺少可核验的收入增速，暂时无法判断增长来源。')
    return { evidence, text }
  }
  if (/估值|市盈率|valuation|expensive/i.test(query)) {
    const evidence = facts(/valuation|fair_value|pe_ratio|multiple|dcf/)
    const text = en ? 'A valuation range depends on earnings and multiples. Missing assumptions cannot be reconstructed.'
      : (evidence.some(e => /fair_value|valuation/.test(e.metric)) ? '以下是归档的估值情景。' : '缺少可核验的估值区间。') + '估值对盈利假设和估值倍数敏感，单一市盈率不能确定合理价格。'
    return { evidence, text }
  }
  return { evidence: /毛利|margin/i.test(query) ? facts(/margin/) : item.evidence.slice(0, 3),
    text: en ? 'These are the archived observations. They do not include subsequent disclosures.'
      : item.decision_status === 'risk_limited' ? '受风险上限约束，需先复查风险条件。'
          : item.decision_status === 'insufficient_data' || !item.evidence.length ? '可核验信息不足，暂无法判断。'
            : item.action === 'hold' ? '当时判断偏中性，后续披露仍需复查。' : '以下为当时可查的证据，后续披露需另行核实。' }
}

function Citation({ row }: { row: Evidence }) {
  const percent = row.unit === 'ratio' && !/pe_ratio|pb_ratio/.test(row.metric)
  const value = percent ? +(row.value * 100).toFixed(4) + '%' : row.value + ' ' + row.unit
  return <details className="break-words rounded-lg bg-slate-50 px-3 py-2 text-sm print:bg-white">
    <summary className="cursor-pointer text-blue-800">{names[row.metric] || row.metric} · {value} · {row.period || row.as_of.slice(0, 10)}</summary>
    <p>原值 {row.value} {row.unit} · 截至 {row.as_of} · {row.quality}</p>
    <p className="break-all">来源 {row.source} · {row.source_ref}</p>
    <p>口径 {row.scope || '未记录'} · {row.basis || '公式未记录'} · 版本 {row.formula_version || '未知'}</p>
    <p className="break-all">{row.ref}</p>
  </details>
}

type Target = { rule_id: string; watch_id: string; version: number; effective_from: string; period: string; operator: string; threshold: string }
type Turn = { targets?: Target[]; question: string; answer: string; refs: string[]; conversation_id: string; turn: number; status: string }
const replyStatus: Record<string, string> = {
  blocked: '证据审计阻断',
  verified: '模型选取引用，原值核对', scripted: '公开环境 · 规则摘录', model_unavailable: '模型不可用，仅列归档证据',
  partial: '已忽略未核验内容', invalid_reference: '无合法模型引用，仅列归档证据', timeout: '模型超时，仅列归档证据',
  insufficient: '缺少证据', new_research: '需要新研究', target_unknown: '目标未确认', target_compared: '原定条件对照', target_ambiguous: '需选择目标', archived_context: '仅原报告',
}

function FollowUps({ view, symbol }: { view: Reading; symbol: string }) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [question, setQuestion] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const retry = useRef<{ question: string; id: string } | null>(null)
  const pending = useRef<AbortController | null>(null)
  async function ask(target?: Target) {
    const q = target ? '单季毛利率和原定目标比呢？' : question.trim()
    if (pending.current || !q) return
    const identity = JSON.stringify([q,target?.rule_id])
    if (retry.current?.question !== identity) retry.current = { question: identity, id: requestKey() }
    const previous = turns.at(-1)
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError('')
    try {
      const base = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
      const response = await fetchOrUnreachable(base + '/api/research/reports/' + encodeURIComponent(view.thread_id) + '/follow-ups', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify({ question: q, symbol, request_id: retry.current.id, version: view.version,
          target_rule_id: target?.rule_id, conversation_id: previous?.conversation_id, turn: previous?.turn || 0 }),
      })
      if (!response.ok) throw new Error(response.status === 404 ? '报告已删除或不可访问' : response.status === 409
        ? '报告或会话已变化，请重新打开报告' : response.status === 429 ? '已达到追问上限' : '追问未完成，请重试')
      const data = await response.json() as Turn
      setTurns(list => [...list, data])
      setQuestion('')
      retry.current = null
    } catch (e) {
      setError(controller.signal.aborted ? '已取消，仍可浏览原报告' : e instanceof Error ? e.message : '追问未完成')
    } finally {
      setBusy(false)
      pending.current = null
    }
  }
  return <details className="no-print border-t pt-3">
    <summary className="cursor-pointer font-medium text-blue-800">继续追问 · {symbol}</summary>
    <p className="mt-2 text-xs text-slate-500">仅使用这份报告。对话只在当前页面保留。</p>
    {turns.map(turn => <div key={turn.turn} className="my-3 space-y-2 text-sm">
      <p className="font-semibold">{turn.question}</p><p>{turn.answer}</p>
      <p className="text-xs text-slate-500">{replyStatus[turn.status]}</p>
      {turn.targets?.map(t => <p key={t.rule_id} className="text-xs text-slate-600">
        <Link className="underline" href={'/watchlist/' + encodeURIComponent(t.watch_id)}>{t.period} · 条件第 {t.version} 版 · {t.effective_from.slice(0,10)}</Link>
        {turn.status === 'target_ambiguous' && <button disabled={busy} className="ml-2 text-blue-800 underline" onClick={() => void ask(t)}>按 {t.operator} {+(Number(t.threshold)*100).toFixed(6)}% 比较</button>}
      </p>)}
      {view.by_symbol[symbol].evidence.filter(e => turn.refs.includes(e.ref)).map(row => <Citation key={row.ref} row={row} />)}
    </div>)}
    <form className="mt-3 space-y-2" onSubmit={e => { e.preventDefault(); void ask() }}>
      {['依据是哪一期？', '还有什么反例？'].map(q => <button className="mr-2 text-sm underline" type="button" key={q} onClick={() => setQuestion(q)}>{q}</button>)}
      <textarea className="w-full rounded-md border p-2 text-sm" disabled={busy} aria-label={'追问 ' + symbol} value={question} maxLength={500} onChange={e => setQuestion(e.target.value)} />
      <button className="rounded-md bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50" disabled={busy || !question.trim()}>{busy ? '正在核对' : '发送追问'}</button>
      {busy && <button type="button" className="ml-3" onClick={() => pending.current?.abort()}>取消</button>}
      {error && <p role="alert">{error}</p>}
    </form>
  </details>
}

export function ReportBrief({ view, report, writable, onWatch }: {
  view: Reading; report?: Record<string, unknown> | null; writable?: boolean; onWatch: (symbol: string) => void
}) {
  const available = view.symbols.filter(s => view.status !== 'partial' || view.by_symbol[s].available)
  const missing = view.symbols.filter(s => !available.includes(s))
  const source = view.source === 'react' ? '智能体' : view.source === 'pipeline' ? '多维分析' : '来源未记录'
  return <section className="space-y-3 break-words rounded-xl bg-white p-4 sm:p-6 print:p-0">
    <p className="text-xs text-slate-500" title={view.observed_at || undefined}>归档研究 · {source} · {view.observed_at?.slice(0,10) || '报告时间未知'} · {statusZh(view.status)}</p>
    {view.query.length > 90 ? <><details className="print:hidden"><summary className="cursor-pointer">{view.query.slice(0, 90)}… 展开问题</summary>{view.query}</details><h2 className="hidden print:block">{view.query}</h2></>
      : <h2 className="text-lg font-semibold">{view.query || '未记录原问题'}</h2>}
    {view.status === 'partial' && <p className="text-sm text-amber-800">可用标的 {available.join('、') || '无'} · 缺失标的 {missing.join('、') || '无，部分分析步骤未完成'}</p>}
    {available.map(symbol => {
      const item = view.by_symbol[symbol]
      const { text, evidence } = answer(view.query, item)
      return <article key={view.version + symbol} className="space-y-3 border-t pt-4">
        <h3 className="font-semibold">{symbol} · {item.market === 'cn' ? 'A 股' : item.market === 'hk' ? '港股' : item.market === 'us' ? '美股' : '市场未知'} · {quotePrice(item.price, item.currency)}</h3>
        <p className="text-xs text-slate-600" title={item.as_of || undefined}>行情截至 {item.as_of?.slice(0,10) || '未知'} · 证据审计 {audits[item.audit]}</p>
        <p className="leading-relaxed">{text}</p>
        <p className="text-sm text-amber-800">限制 · {item.gaps.map(g => gaps[g] || g).join('；') || '仅反映报告当时可见信息'}</p>
        {evidence.map(row => <Citation row={row} key={row.ref} />)}
        <p className="hidden break-all text-xs print:block">引用 · {evidence.map(e => e.ref + ' / ' + e.source_ref).join('；') || '无'} · {view.version}</p>
        <p className="text-sm">反证 · {item.counter || '未留可核验的反证'}</p>
        <p className="text-sm">下次验证 · {item.condition || '暂无自动条件，可手动选择复查日期。'}</p>
        <div className="no-print flex flex-wrap items-center gap-3 text-sm">
          {writable ? <button className="font-medium underline" onClick={() => onWatch(symbol)}>设定复查 · {symbol}</button>
            : <Link className="underline" href="/demo/research">在案例中试跟踪</Link>}
          <ReportComparison threadId={view.thread_id} symbol={symbol} />
          <Link className="underline" href={retryHref([symbol], view.query)}>按最新数据重新研究</Link>
        </div>
        <FollowUps view={view} symbol={symbol} />
      </article>
    })}
    {available.length > 1 && report && <PeerComparison report={report} reading={view} />}
  </section>
}
