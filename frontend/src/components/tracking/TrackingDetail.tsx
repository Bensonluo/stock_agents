'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { AutomationActions } from '@/components/automation/AutomationActions'
import { ReviewActions } from './ReviewActions'
import { ReportComparison } from './ReportComparison'
import { Archive, BellRing, ClipboardCheck, FileText, Pause, Play, RefreshCw } from 'lucide-react'
import { decimalValid, isoDate, request, research, ResearchError, type Detail, type RuleInput } from '@/lib/research-api'
import { metricExplanation, reportHref, researchZh } from '@/lib/research-zh'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Notice } from '@/components/ui/notice'
import { Textarea } from '@/components/ui/textarea'
import { useWorkspace, WorkspaceNotice } from './Workspace'
import { RiskTagsEditor } from './RiskTagsEditor'
import { marketZh } from '@/lib/key-vocabulary'
import { pairsReading } from '@/lib/compact-reading'
import { DatePicker } from '@/components/ui/date-picker'

const percent = (v: string | null | undefined) => {
  if (v == null || !Number.isFinite(Number(v))) return '未提供'
  const digits = Math.min(8, Math.max(1, (v.split('.')[1]?.length ?? 0) - 2))
  return `${(Number(v) * 100).toFixed(digits)}%`
}
const points = (v: string | null | undefined) => v != null && Number.isFinite(Number(v)) ? `${(Number(v) * 100).toFixed(Math.min(8, Math.max(1, (v.split('.')[1]?.length ?? 0) - 2)))} 个百分点` : '未提供'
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
function FactCard({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="min-w-0 rounded-lg border border-slate-200 bg-white p-4 break-words shadow-sm">
    <h2 className="mb-2 text-sm font-semibold text-slate-900">{title}</h2>
    <div className="space-y-1.5 text-sm text-slate-700">{children}</div>
  </section>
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
  const [archiving, setArchiving] = useState(false)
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
  const archive = async () => {
    if (archiving || data?.watch_item.status === 'archived') return
    setArchiving(true)
    try {
      if (await mutate(`/research/watch-items/${encodeURIComponent(id)}/status`, { status: 'archived' })) {
        setArchiveConfirm(false)
        setData(current => current ? { ...current, watch_item: { ...current.watch_item, status: 'archived' } } : current)
      }
    } finally {
      setArchiving(false)
    }
  }
  const check = data?.checks.reduce<typeof data.checks[number] | undefined>((latest, item) => !latest || item.checked_at > latest.checked_at ? item : latest, undefined)
  const previous = data?.checks.filter(item => check && item.id !== check.id && item.rule_version_id === check.rule_version_id && item.target_period === previousQuarter(check.target_period) && !item.superseded_by && item.evidence?.value != null).sort((a, b) => b.checked_at.localeCompare(a.checked_at))[0]
  const periodChange = check?.evidence?.value != null && previous?.evidence?.value != null ? String(Number((Number(check.evidence.value) - Number(previous.evidence.value)).toPrecision(12))) : null
  const evidence = check?.evidence
  const previousReading = evidence?.previous_quarter_difference != null
    ? `${points(evidence.previous_quarter_difference)}${evidence.previous_quarter ? `（${evidence.previous_quarter.period}：${percent(evidence.previous_quarter.value)}）` : ''}`
    : evidence?.previous_quarter_unavailable
      ? `未提供（${previousReasons[evidence.previous_quarter_unavailable]}）`
      : points(evidence && ('previous_quarter_difference' in evidence || 'previous_quarter_unavailable' in evidence) ? null : periodChange)
  const latestReport = data?.reports.reduce<typeof data.reports[number] | undefined>((latest,report)=>
    !latest || Date.parse(report.created_at)>Date.parse(latest.created_at) ? report : latest,undefined)
  const reviewCheck = data?.checks.filter(item => item.outcome === 'not_met' && !item.superseded_by && !data.reviews.some(r => r.check_id === item.id && ['maintain', 'revise', 'end'].includes(r.action))).sort((a, b) => b.checked_at.localeCompare(a.checked_at))[0]
  const activeReview = !data?.tasks && Boolean(reviewCheck)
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
    try { const value = await request<{ trial: { outcome: string; reason?: string; value: string | null; difference: string | null } }>(`/research/rules/${encodeURIComponent(data.rule.id)}/trial`, { threshold: threshold.trim() }); setTrial(`${researchZh(value.trial.outcome)} ${value.trial.reason ? researchZh(value.trial.reason) : ''} · 值 ${percent(value.trial.value)} · 差额 ${points(value.trial.difference)}`) } catch (e) { setError(e instanceof Error ? e.message : '试算失败') }
  }
  return <div className="min-w-0 space-y-5"><WorkspaceNotice {...state} />{state.workspace?.writable && data && <>
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 p-5 pb-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-base font-semibold tracking-tight text-slate-900">{data.watch_item.symbol}</span>
          <Badge variant="secondary">{marketZh(data.watch_item.market)}</Badge>
          <Badge variant={data.watch_item.status === 'active' ? 'success' : 'outline'}>{researchZh(data.watch_item.status)}</Badge>
        </div>
        <div className="flex flex-wrap gap-2">
          {data.watch_item.status !== 'archived' && <>
            <Button type="button" size="sm" variant="outline" onClick={() => mutate(`/research/watch-items/${encodeURIComponent(id)}/status`, { status: data.watch_item.status === 'paused' ? 'active' : 'paused' })}>
              {data.watch_item.status === 'paused' ? <Play className="mr-1.5 h-3.5 w-3.5" /> : <Pause className="mr-1.5 h-3.5 w-3.5" />}
              {data.watch_item.status === 'paused' ? '恢复' : '暂停'}
            </Button>
            <Button type="button" size="sm" variant="outline" className="text-slate-600 hover:text-red-700" onClick={() => setArchiveConfirm(true)}><Archive className="mr-1.5 h-3.5 w-3.5" />归档</Button>
          </>}
        </div>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <p className="text-xs text-muted-foreground">暂停将停止跟踪；归档结束跟踪，再次关注需要新的确认。</p>
        {archiveConfirm && data.watch_item.status !== 'archived' && <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="min-w-0 flex-1 break-words">归档将结束跟踪，再次关注需要新的确认。</p>
          <Button type="button" size="sm" variant="destructive" disabled={archiving} onClick={archive}>确认归档</Button>
          <Button type="button" size="sm" variant="outline" disabled={archiving} onClick={() => setArchiveConfirm(false)}>取消归档</Button>
        </div>}
      </CardContent>
    </Card>

    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-3">
        <CardTitle className="flex items-center gap-2 text-base"><FileText className="h-4 w-4 text-blue-600" />原预期</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        <p className="text-sm leading-relaxed text-slate-800 break-words">{data.thesis?.statement || '未填写理由'}</p>
        {data.rule?.kind === 'manual' ? <p>人工复查 · {data.rule.note} · {data.rule.deadline_at ?? '未设置日期'}</p> : <p className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700 break-words">条件：{researchZh(data.rule?.metric)} {data.rule?.operator} {percent(data.rule?.threshold)} · 报告期 {data.rule?.target_period || '下次披露'}</p>}
        {data.rule && data.rule.kind !== 'manual' && !data.rule.target_period && <p className="text-xs leading-relaxed text-muted-foreground">条件按一个报告期生效：该期披露并核对后进入复查，更正观察期结束后不再自动检查；要继续跟踪下一期，请在复查里用“修订”建立新的条件。</p>}
        <div className="space-y-1.5 border-t border-slate-100 pt-3">
          <h3 className="text-xs font-medium text-slate-500">版本历史</h3>
          <ul className="space-y-1 text-xs text-slate-600">{data.theses.map(t => <li key={`${t.id}-${t.version}`} className="break-words">版本 {t.version}：{t.statement}</li>)}</ul>
        </div>
        {data.thesis?.statement && <AutomationActions thesisId={data.thesis.id} symbol={data.watch_item.symbol} statement={data.thesis.statement} period={data.rule?.target_period} />}
        {latestReport && <ReportComparison threadId={latestReport.thread_id} symbol={data.watch_item.symbol} />}
        {data.reports.length > 0 && <div className="flex flex-wrap gap-3">{data.reports.map(r => <Link key={r.thread_id} href={reportHref(r.thread_id)} className="text-sm text-blue-700 hover:underline">查看原报告 </Link>)}</div>}
        {data.thesis && <details className="rounded-lg border border-slate-200 bg-slate-50/60" onToggle={e => setRiskTagsOpen(e.currentTarget.open)}>
          <summary className="cursor-pointer list-none px-3 py-2.5 text-sm font-medium text-slate-700 hover:text-slate-900">共同风险标签</summary>
          {riskTagsOpen && <div className="px-3 pb-3"><RiskTagsEditor thesisId={data.thesis.id} /></div>}
        </details>}
      </CardContent>
    </Card>

    <div className="grid gap-4 sm:grid-cols-2">
      <FactCard title="可比事实">
        <p>结果：{researchZh(check?.outcome)}</p>
        <p>数值：{percent(check?.evidence?.value)}</p>
        <p className="text-xs text-muted-foreground">披露时间：{check?.evidence?.disclosed_at ?? '未提供'} · 取得时间：{check?.evidence?.obtained_at ?? '未提供'} · 修订：{check?.evidence?.revision ?? '未提供'}</p>
      </FactCard>
      <FactCard title="差额">
        <p>相对基准：{points(check?.difference)}</p>
        <p>相对上期：{previousReading}</p>
      </FactCard>
      <FactCard title="可能解释">
        <p>{metricExplanation(data.rule?.metric) ?? '暂无指标说明'}</p>
      </FactCard>
      <FactCard title="还需核实">
        <p>{check?.reason ? researchZh(check.reason) : check?.evidence ? '请核对来源和口径' : '等待可比数据'}</p>
      </FactCard>
    </div>

    {data.rule && data.rule.kind !== 'manual' && data.watch_item.status === 'active' && <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-3">
        <CardTitle className="flex items-center gap-2 text-base"><ClipboardCheck className="h-4 w-4 text-blue-600" />检查与试算</CardTitle>
        <CardDescription>试算只改变预览，不修改档案。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        <div className="flex flex-wrap items-end gap-3">
          <Button type="button" variant="outline" onClick={() => mutate(`/research/rules/${encodeURIComponent(data.rule!.id)}/check`, { expected_version: data.rule!.version })}><RefreshCw className="mr-1.5 h-4 w-4" />手动检查</Button>
          <div className="space-y-1.5">
            <Label htmlFor="trial-threshold" className="text-xs">试算基准值</Label>
            <Input id="trial-threshold" className="h-9 w-40" value={threshold} onChange={e => setThreshold(e.target.value)} />
          </div>
          <Button type="button" size="sm" className="h-9" onClick={runTrial}>试算</Button>
        </div>
        {trial && <Notice tone="info">{trial}</Notice>}
      </CardContent>
    </Card>}

    {data.tasks?.map(task => <div key={task.id + task.version}>
      {task.review && <p className="text-sm">{task.kind === 'manual_due' ? '人工复查记录' : '沿用原复查记录'} · {task.review.reason}</p>}
      {data.watch_item.status === 'active' && <ReviewActions task={task} reload={load} canContinue={data.rule?.id === task.rule_id} />}
    </div>)}
    {activeReview && !snoozed && <Card className="border-blue-200 bg-blue-50/30 shadow-sm">
      <CardHeader className="p-5 pb-3">
        <CardTitle className="flex items-center gap-2 text-base"><BellRing className="h-4 w-4 text-blue-600" />复查</CardTitle>
        <CardDescription>记录对这条预期的判断；修订会建立新的条件。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        <div className="space-y-1.5">
          <Label htmlFor="review-reason">原因或查证笔记</Label>
          <Textarea id="review-reason" rows={3} value={reason} onChange={e => setReason(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs">稍后再看的日期</Label>
          <DatePicker aria-label="稍后再看的日期" className="h-9 w-auto" value={until} onChange={setUntil} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={() => resolve('maintain')}>维持</Button>
          <Button type="button" size="sm" variant="outline" onClick={() => setRevision(true)}>修订</Button>
          <Button type="button" size="sm" variant="outline" onClick={() => resolve('snooze')}>稍后再看</Button>
          <Button type="button" size="sm" variant="outline" onClick={() => resolve('note')}>继续查证</Button>
          <Button type="button" size="sm" variant="ghost" className="text-red-700 hover:bg-red-50 hover:text-red-800" onClick={() => resolve('end')}>结束</Button>
        </div>
        {revision && <div className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
          <p className="text-xs text-muted-foreground">新条件从现在起生效，旧版本仍用于旧期间。</p>
          <div className="space-y-1.5">
            <Label htmlFor="revise-threshold" className="text-xs">新基准值</Label>
            <Input id="revise-threshold" className="h-9 w-40" value={threshold} onChange={e => setThreshold(e.target.value)} />
          </div>
          <Button type="button" size="sm" onClick={() => resolve('revise')}>确认修订</Button>
        </div>}
      </CardContent>
    </Card>}
    {!data.tasks && snoozed && <Notice tone="info" role="status">已稍后再看，至 {snooze?.effective_at}</Notice>}
    {conflict != null && <div role="alert" className="space-y-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
      <p className="font-medium">版本冲突，请比较最新版本和您的输入后重试。</p>
      <p>您的基准值：{threshold}，原因：{reason}</p>
      <p className="max-h-64 overflow-auto break-words">最新版本：{pairsReading(conflict)}</p>
    </div>}
  </>}{error && <Notice tone="error" role="alert">{error}</Notice>}</div>
}
