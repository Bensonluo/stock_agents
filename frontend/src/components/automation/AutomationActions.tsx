'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { newKey, request, ResearchError } from '@/lib/research-api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

type Props = { thesisId: string; symbol: string; statement: string; period?: string | null }
type Kind = 'counter_research' | 'announcement_check'
type Material = {
  id: string
  version?: string
  source?: string
  disclosed_at: string
  text: string
  classification: string
  numeric_evidence?: { location: string; source: string; as_of: string; value: string; unit: string }[]
}
type Citation = {
  issuer: string
  disclosed_at: string
  version: string
  period: string
  scope: string
  page: string
  row: string
  column: string
  value: string
  currency: string
  unit: string
}
type Result = {
  supports?: Material[]
  refutations?: Material[]
  neutral?: Material[]
  gaps?: (string | { reason: string; id?: string })[]
  citations?: Citation[]
  status?: string
}
type Run = {
  id: string
  status: string
  created_at: string
  stop_reason?: string
  version: number
  subject: Record<string, string>
  kind: Kind
  used: { documents: number; model_calls: number; elapsed_seconds: number }
  elapsed_seconds?: number
  result?: Result
}
const labels: Record<string, string> = {
  queued: '已排队',
  running: '核对中',
  completed: '核对完毕',
  cancelled: '已取消',
  interrupted: '执行中断',
  failed: '核对失败',
  timed_out: '已超时',
  timeout: '已达到时限',
  document_budget: '材料额度已用完',
  model_budget: '模型额度已用完',
  process_restarted: '服务重启',
  model_unavailable: '模型暂不可用',
  materials_source_unavailable: '尚未接入可用的研究材料',
  announcement_source_unavailable: '尚未接入公告来源',
  not_found: '没有找到匹配材料',
  invalid_claims: '未能从原判断中核实问题或数字',
  irrelevant_material: '材料与本次问题不符',
  unsupported_number: '材料中的数字缺少可定位的依据',
  numeric_evidence_incomplete: '数字依据不完整',
  disclosure_time_unavailable: '披露时间未知或晚于截止时间',
  stance_unconfirmed: '无法确定材料立场',
  novelty_baseline_missing: '缺少原判断时间',
  symbol_mismatch: '标的不符',
  source_or_cell_missing: '未找到对应公告或单元格',
  disclosure_or_issuer_unverified: '披露时点或标的不符',
  citation_incomplete: '缺少出处或正文',
  version_unconfirmed: '版本未经确认',
  conflicting_statement_or_basis: '口径或数值有冲突',
  citation_limit: '引用超过上限，需人工核对',
  support_missing: '缺少支持材料',
  refutation_missing: '缺少反例',
  thesis_not_found: '找不到这版判断',
}
const url = '/research/automations'
const active = (r: Run | null) => !!r && ['queued', 'running'].includes(r.status)

function Evidence({ result }: { result: Result }) {
  return (
    <div className="space-y-3 text-sm">
      {(
        [
          ['supports', '支持'],
          ['refutations', '削弱'],
          ['neutral', '立场不明'],
        ] as const
      ).map(([key, label]) =>
        result[key]?.map((e, i) => (
          <details key={key + i} className="rounded border bg-white p-3">
            <summary className="cursor-pointer">
              {label} · {e.classification === 'new_evidence' ? '新材料' : '已有材料'} · {e.source || e.id}
            </summary>
            <p className="my-2">{e.text}</p>
            <p className="text-xs text-slate-600">
              {e.id} {e.version} · 披露于 {e.disclosed_at}
            </p>
            {e.numeric_evidence?.map((n, j) => (
              <p key={j}>
                {n.value} {n.unit} · {n.source} · {n.location} · {n.as_of}
              </p>
            ))}
          </details>
        )),
      )}
      {result.citations?.map((c, i) => (
        <div key={i} className="rounded border bg-white p-3">
          <p>
            {result.status === 'answered' ? '核对值' : '待核实'} · {c.period} · {c.value} {c.currency} {c.unit}
          </p>
          <p className="text-xs">
            {c.issuer} {c.version} · {c.scope} · 第 {c.page} 页 · {c.row} 行 / {c.column} 列 · {c.disclosed_at}
          </p>
        </div>
      ))}
      {!!result.gaps?.length && (
        <div>
          <h4 className="font-semibold">待补证据</h4>
          <ul>
            {result.gaps.map((g, i) => (
              <li key={i}>
                {typeof g !== 'string' && g.id && g.id + ' · '}
                {labels[typeof g === 'string' ? g : g.reason] ?? '需人工核对'}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs">
            请补充公告原文，或在跟踪条件里设置人工复查日期。缺少反例不能证明判断成立。
          </p>
        </div>
      )}
    </div>
  )
}

export function AutomationActions(props: Props) {
  return <Task key={props.thesisId} {...props} />
}

function Task({ thesisId, symbol, statement, period }: Props) {
  const [quarter, setQuarter] = useState(period ?? '')
  const [run, setRun] = useState<Run | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const inflight = useRef(false)
  const replay = useRef({ signature: '', key: '' })
  const running = active(run)
  const id = run?.id
  const storageKey = 'research.task.' + thesisId
  useEffect(() => {
    let live = true
    const saved = sessionStorage.getItem(storageKey)
    if (saved)
      request<Run>(url + '/' + encodeURIComponent(saved))
        .then((value) => {
          if (live && value.subject?.thesis_id === thesisId && !inflight.current) setRun((prev) => prev ?? value)
        })
        .catch(() => {})
    return () => {
      live = false
    }
  }, [storageKey, thesisId])
  useEffect(() => {
    if (!id || !running || busy) return
    let live = true
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const value = await request<Run>(url + '/' + encodeURIComponent(id!))
        if (!live) return
        setRun(value)
        setError('')
        if (active(value)) timer = setTimeout(poll, 1000)
      } catch {
        if (live) setError('暂时无法获取进度，可重新查询。')
      }
    }
    timer = setTimeout(poll, 350)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [busy, id, running, refresh])
  async function submit(kind: Kind | 'cancel' | 'resume') {
    if (inflight.current) return
    inflight.current = true
    setBusy(true)
    setError('')
    const cancel = kind === 'cancel'
    const retry = kind === 'resume'
    const endpoint = cancel ? url + '/' + encodeURIComponent(run!.id) + '/cancel' : url
    const subject = retry
      ? run!.subject
      : {
          thesis_id: thesisId,
          symbol,
          ...(kind === 'announcement_check' ? { period: quarter.trim(), field: 'revenue' } : {}),
        }
    const body = cancel
      ? { expected_version: run!.version }
      : {
          kind: retry ? run!.kind : kind,
          subject,
          background: true,
          expected_version: retry ? run!.version : 0,
          retry_of: retry ? run!.id : undefined,
        }
    const signature = JSON.stringify([endpoint, body])
    try {
      if (replay.current.signature !== signature) replay.current = { signature, key: newKey() }
      const value = await request<Run>(endpoint, { ...body, idempotency_key: replay.current.key })
      replay.current = { signature: '', key: '' }
      setRun(value)
      sessionStorage.setItem(storageKey, value.id)
    } catch (e) {
      const code = e instanceof ResearchError ? (e.detail as { code?: string })?.code : null
      setError(
        code === 'feature_disabled'
          ? '当前未开启这项核查，可先体验虚构案例。'
          : code === 'too_many_runs'
            ? '已有四个任务执行中，请稍后再试。'
            : e instanceof Error
              ? e.message
              : '暂时无法核对',
      )
    } finally {
      inflight.current = false
      setBusy(false)
    }
  }
  const exhausted =
    run &&
    (run.used.elapsed_seconds >= 120 ||
      ['document_budget', 'model_budget', 'timeout'].includes(run.stop_reason ?? ''))
  return (
    <details className="min-w-0 space-y-3 break-words rounded-xl border bg-slate-50 p-4 text-sm">
      <summary className="cursor-pointer font-semibold text-blue-800">找反例与核对公告</summary>
      <p>
        {symbol} · 本版判断「{statement}」
      </p>
      <p className="text-xs text-slate-600">
        仅核对提交时已披露的材料。每次任务最多 5 份材料、3 次模型调用、120 秒。续跑沿用原额度，不会改动判断或持仓。
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <Button size="sm" disabled={busy || running} onClick={() => submit('counter_research')}>
          查找支持与反例
        </Button>
        <label className="text-xs">
          报告期
          <Input
            className="mt-1 h-9 max-w-36"
            placeholder="如 2026Q3"
            value={quarter}
            onChange={(e) => setQuarter(e.target.value)}
          />
        </label>
        <Button
          variant="outline"
          size="sm"
          disabled={busy || running || !/^\d{4}(Q[1-4])?$/.test(quarter.trim())}
          onClick={() => submit('announcement_check')}
        >
          核对公告收入
        </Button>
      </div>
      {run && (
        <section aria-live="polite" className="space-y-2">
          <h4 className="font-semibold">
            {run.kind === 'announcement_check' ? run.subject.period + ' 营业收入' : '反例查证'} ·{' '}
            {labels[run.status] ?? '状态未知'}
          </h4>
          <p className="text-xs">
            截至 {run.created_at} · 已用 {run.used.documents} 份材料，{run.used.model_calls} 次模型，
            {Math.ceil(run.elapsed_seconds ?? run.used.elapsed_seconds)} 秒
          </p>
          {run.stop_reason && <p>{labels[run.stop_reason] ?? '本次未完成核查'}</p>}
          {running && (
            <Button variant="outline" size="sm" disabled={busy} onClick={() => submit('cancel')}>
              取消核对
            </Button>
          )}
          {!running && run.status !== 'completed' && !exhausted && (
            <Button size="sm" disabled={busy} onClick={() => submit('resume')}>
              从已完成步骤续跑
            </Button>
          )}
          {run.status === 'completed' && run.result && <Evidence result={run.result} />}
        </section>
      )}
      {error && (
        <p role="alert">
          {error}{' '}
          {running && (
            <button className="text-blue-700" onClick={() => setRefresh((n) => n + 1)}>
              重新查询
            </button>
          )}
        </p>
      )}
      <Link className="inline-block text-blue-700 underline" href="/demo/research">
        查看虚构案例
      </Link>
    </details>
  )
}
