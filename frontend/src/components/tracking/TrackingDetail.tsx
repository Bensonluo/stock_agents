'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { decimalValid, isoDate, request, research, ResearchError, type Detail, type RuleInput } from '@/lib/research-api'
import { metricExplanation, reportHref, researchZh } from '@/lib/research-zh'
import { useWorkspace, WorkspaceNotice } from './Workspace'
import { RiskTagsEditor } from './RiskTagsEditor'

const percent = (v: string | null | undefined) => {
  if (v == null || !Number.isFinite(Number(v))) return '未提供'
  const digits = Math.min(8, Math.max(1, (v.split('.')[1]?.length ?? 0) - 2))
  return `${(Number(v) * 100).toFixed(digits)}%`
}
const points = (v: string | null | undefined) => v != null && Number.isFinite(Number(v)) ? `${(Number(v) * 100).toFixed(1)} 个百分点` : '未提供'
const previousReasons = {
  first_quarter_of_record: '记录里没有上一季度的数值',
  not_visible_at_check: '上一季度的数值在检查时尚未可见',
  not_comparable: '与上一季度的口径不可比',
} as const
const previousQuarter = (period: string | null) => {
  const match = period?.match(/^(\d{4})Q([1-4])$/)
  if (!match) return null
  const year = Number(match[1])
  const quarter = Number(match[2])
  return quarter === 1 ? `${year - 1}Q4` : `${year}Q${quarter - 1}`
}
export function TrackingDetail({ id }: { id: string }) {
  const state = useWorkspace()
  const [data, setData] = useState<Detail | null>(null)
  const [error, setError] = useState('')
  const [reason, setReason] = useState('')
  const [until, setUntil] = useState('')
  const [threshold, setThreshold] = useState('')
  const [revision, setRevision] = useState(false)
  const [archiveConfirm, setArchiveConfirm] = useState(false)
  const [riskTagsOpen, setRiskTagsOpen] = useState(false)
  const [trial, setTrial] = useState<string | null>(null)
  const [conflict, setConflict] = useState<unknown>(null)
  const [clock, setClock] = useState(() => Date.now())
  const load = useCallback(() => research.detail(id).then(v => { if (v) { setData(v); setThreshold(v.rule?.threshold ?? ''); setClock(Date.now()) } else setError('无法读取跟踪详情') }).catch(() => setError('无法读取跟踪详情')), [id])
  useEffect(() => { if (state.workspace?.writable) void load() }, [state.workspace, load])
  const mutate = async (path: string, body: unknown) => {
    setError(''); setConflict(null)
    try { await request(path, body); await load(); return true } catch (e) {
      if (e instanceof ResearchError && e.status === 409) setConflict(e.detail)
      setError(e instanceof Error ? e.message : '操作失败'); return false
    }
  }
  const check = data?.checks.reduce<typeof data.checks[number] | undefined>((latest, item) => !latest || item.checked_at > latest.checked_at ? item : latest, undefined)
  const previous = data?.checks.filter(item => check && item.id !== check.id && item.rule_version_id === check.rule_version_id && item.target_period === previousQuarter(check.target_period) && !item.superseded_by && item.evidence?.value != null).sort((a, b) => b.checked_at.localeCompare(a.checked_at))[0]
  const periodChange = check?.evidence?.value != null && previous?.evidence?.value != null ? String(Number(check.evidence.value) - Number(previous.evidence.value)) : null
  const evidence = check?.evidence
  const previousReading = evidence?.previous_quarter_difference != null
    ? `${points(evidence.previous_quarter_difference)}${evidence.previous_quarter ? `（${evidence.previous_quarter.period}：${percent(evidence.previous_quarter.value)}）` : ''}`
    : evidence?.previous_quarter_unavailable
      ? `未提供（${previousReasons[evidence.previous_quarter_unavailable]}）`
      : points(evidence && ('previous_quarter_difference' in evidence || 'previous_quarter_unavailable' in evidence) ? null : periodChange)
  const reviewCheck = data?.checks.filter(item => item.outcome === 'not_met' && !item.superseded_by && !data.reviews.some(r => r.check_id === item.id && ['maintain', 'revise', 'end'].includes(r.action))).sort((a, b) => b.checked_at.localeCompare(a.checked_at))[0]
  const activeReview = Boolean(reviewCheck)
  const snooze = reviewCheck && data?.reviews.filter(r => r.check_id === reviewCheck.id && r.action === 'snooze').at(-1)
  const snoozeAt = snooze ? new Date(snooze.effective_at).getTime() : 0
  const snoozed = snoozeAt > clock
  useEffect(() => {
    if (!snoozed) return
    const timer = window.setTimeout(() => setClock(Date.now()), Math.min(snoozeAt - clock, 2_147_483_647))
    return () => window.clearTimeout(timer)
  }, [snoozed, snoozeAt, clock])
  const resolve = async (action: string) => {
    if (!reviewCheck || !data?.thesis) return
    if (['maintain', 'revise', 'end'].includes(action) && !reason.trim()) { setError('请填写原因'); return }
    if (action === 'note' && !reason.trim()) { setError('请填写查证笔记'); return }
    let new_rule: RuleInput | undefined
    if (action === 'revise') {
      if (!data.rule?.metric || !data.rule.operator || !decimalValid(threshold)) { setError('基准值须为有效十进制数。'); return }
      new_rule = { kind: 'metric', metric: data.rule.metric, operator: data.rule.operator, threshold: threshold.trim(), target_period: null, deadline_at: null }
    }
    if (action === 'snooze' && !until) { setError('请选择稍后再看的日期'); return }
    await mutate(`/research/reviews/${encodeURIComponent(reviewCheck.id)}/resolve`, { item_version: data.thesis.version, action, reason: reason.trim() || undefined, snooze_until: action === 'snooze' ? isoDate(until) : undefined, new_rule })
  }
  const runTrial = async () => {
    if (!data?.rule) return
    if (!decimalValid(threshold)) { setError('基准值须为有效十进制数。'); return }
    try { const value = await request<{ trial: { outcome: string; value: string | null; difference: string | null } }>(`/research/rules/${encodeURIComponent(data.rule.id)}/trial`, { threshold: threshold.trim() }); setTrial(`${researchZh(value.trial.outcome)} · 值 ${percent(value.trial.value)} · 差额 ${points(value.trial.difference)}`) } catch (e) { setError(e instanceof Error ? e.message : '试算失败') }
  }
  return <div className="min-w-0 space-y-4"><WorkspaceNotice {...state} />{state.workspace?.writable && data && <>
    <p>{data.watch_item.market} · {data.watch_item.symbol} · {researchZh(data.watch_item.status)}</p>
    <section><h2>原预期</h2><p>{data.thesis?.statement || '未填写理由'}</p><p>条件：{researchZh(data.rule?.metric)} {data.rule?.operator} {percent(data.rule?.threshold)} · 报告期 {data.rule?.target_period || '下次披露'}</p>{data.rule && !data.rule.target_period && <p>条件按一个报告期生效：该期披露并核对后进入复查，更正观察期结束后不再自动检查；要继续跟踪下一期，请在复查里用“修订”建立新的条件。</p>}<h3>版本历史</h3><ul>{data.theses.map(t => <li key={`${t.id}-${t.version}`}>版本 {t.version}：{t.statement}</li>)}</ul>{data.reports.map(r => <Link key={r.thread_id} href={reportHref(r.thread_id)}>查看原报告 </Link>)}</section>
    {data.thesis && <details onToggle={e => setRiskTagsOpen(e.currentTarget.open)}><summary>共同风险标签</summary>{riskTagsOpen && <RiskTagsEditor thesisId={data.thesis.id} />}</details>}
    <section><h2>可比事实</h2><p>结果：{researchZh(check?.outcome)}</p><p>数值：{percent(check?.evidence?.value)}</p><p>披露时间：{check?.evidence?.disclosed_at ?? '未提供'} · 取得时间：{check?.evidence?.obtained_at ?? '未提供'} · 修订：{check?.evidence?.revision ?? '未提供'}</p></section>
    <section><h2>差额</h2><p>相对基准：{points(check?.difference)}</p><p>相对上期：{previousReading}</p></section>
    <section><h2>可能解释</h2><p>{metricExplanation(data.rule?.metric) ?? '暂无指标说明'}</p></section>
    <section><h2>还需核实</h2><p>{check?.reason ? researchZh(check.reason) : check?.evidence ? '请核对来源和口径' : '等待可比数据'}</p></section>
    {data.rule && <div><button onClick={() => mutate(`/research/rules/${encodeURIComponent(data.rule!.id)}/check`, { expected_version: data.rule!.version })}>手动检查</button><label className="block">试算基准值 <input className="border" value={threshold} onChange={e => setThreshold(e.target.value)} /></label><button onClick={runTrial}>试算</button><p>试算只改变预览，不修改档案。</p>{trial && <p>{trial}</p>}</div>}
    {activeReview && !snoozed && <section className="space-y-2"><h2>复查</h2><label className="block">原因或查证笔记 <textarea className="block w-full border" value={reason} onChange={e => setReason(e.target.value)} /></label><label>稍后再看的日期 <input type="date" value={until} onChange={e => setUntil(e.target.value)} /></label><div className="flex flex-wrap gap-3"><button onClick={() => resolve('maintain')}>维持</button><button onClick={() => setRevision(true)}>修订</button><button onClick={() => resolve('end')}>结束</button><button onClick={() => resolve('snooze')}>稍后再看</button><button onClick={() => resolve('note')}>继续查证</button></div>{revision && <div><p>新条件从现在起生效，旧版本仍用于旧期间。</p><label>新基准值 <input className="border" value={threshold} onChange={e => setThreshold(e.target.value)} /></label><button onClick={() => resolve('revise')}>确认修订</button></div>}</section>}
    {snoozed && <p>已稍后再看，至 {snooze?.effective_at}</p>}
    {data.watch_item.status !== 'archived' && <div><p>暂停将停止跟踪；归档结束跟踪，再次关注需要新的确认。</p><button onClick={() => mutate(`/research/watch-items/${encodeURIComponent(id)}/status`, { status: data.watch_item.status === 'paused' ? 'active' : 'paused' })}>{data.watch_item.status === 'paused' ? '恢复' : '暂停'}</button><button className="ml-3" onClick={() => setArchiveConfirm(true)}>归档</button>{archiveConfirm && <div><p>归档将结束跟踪，再次关注需要新的确认。</p><button onClick={() => mutate(`/research/watch-items/${encodeURIComponent(id)}/status`, { status: 'archived' })}>确认归档</button><button onClick={() => setArchiveConfirm(false)}>取消归档</button></div>}</div>}
    {conflict != null && <div role="alert"><p>版本冲突，请比较最新版本和您的输入后重试。</p><p>您的基准值：{threshold}，原因：{reason}</p><pre className="overflow-x-auto">{JSON.stringify(conflict, null, 2)}</pre></div>}
  </>}{error && <p role="alert">{error}</p>}</div>
}
