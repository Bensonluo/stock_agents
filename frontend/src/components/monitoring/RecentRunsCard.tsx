'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { ChevronRight, RefreshCw } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Notice } from '@/components/ui/notice'
import { Button } from '@/components/ui/button'
import { API, type HistoryListItem } from '@/lib/utils'
import { statusZh } from '@/lib/status'
import { monitorHref, resultHref } from '@/lib/result-mode'

const RECENT_RUNS = 8
const LIVE_STATUSES = new Set(['running', 'pending', 'loading'])
const STATUS_CLS: Record<string, string> = {
  completed: 'text-emerald-700 bg-emerald-50',
  running: 'text-blue-700 bg-blue-50',
  pending: 'text-slate-600 bg-slate-100',
  failed: 'text-red-700 bg-red-50',
  degraded: 'text-amber-700 bg-amber-50',
}
const FALLBACK_CLS = 'text-slate-600 bg-slate-100'

type Run = HistoryListItem & { live: number; label: string; when: string }

const runLabel = (item: HistoryListItem) =>
  (item.query || '').trim() || item.symbols.join('、') || item.thread_id

const runWhen = (iso: string) => {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('zh-CN', {
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

const toRun = (item: HistoryListItem): Run => ({
  ...item,
  live: LIVE_STATUSES.has(item.status) ? 0 : 1,
  label: runLabel(item),
  when: runWhen(item.updated_at || item.created_at),
})

/* A run still in progress opens its monitor; one that has ended opens the
 * report it left, since its live state is gone once it settles. */
const FINISHED = new Set(['completed', 'degraded', 'failed'])

const runHref = (run: Run) => (FINISHED.has(run.status) ? resultHref : monitorHref)(run.thread_id)

export function RecentRunsCard() {
  const [runs, setRuns] = useState<Run[] | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)

  const load = useCallback(async () => {
    try {
      const response = await API.getHistory(1, RECENT_RUNS)
      setRuns(
        [...response.items]
          .map(toRun)
          .sort((a, b) => a.live - b.live)
          .slice(0, RECENT_RUNS),
      )
      setFailure(null)
    } catch (error) {
      setFailure(error instanceof Error ? error.message : '读取最近的运行记录失败')
    }
  }, [])

  useEffect(() => {
    load()
  }, [load, attempt])

  return (
    <Card data-testid="recent-runs">
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">最近的运行</CardTitle>
        <Button variant="ghost" size="sm" onClick={() => setAttempt((n) => n + 1)}>
          <RefreshCw className="mr-1 h-3.5 w-3.5" aria-hidden />
          刷新
        </Button>
      </CardHeader>
      <CardContent>
        {failure ? (
          <div className="space-y-3">
            <Notice tone="error" role="alert">{failure}</Notice>
            <Button variant="outline" size="sm" onClick={() => setAttempt((n) => n + 1)}>
              重试
            </Button>
          </div>
        ) : runs === null ? (
          <p className="text-sm text-muted-foreground">正在读取…</p>
        ) : runs.length === 0 ? (
          <p className="text-sm text-muted-foreground">还没有运行记录。</p>
        ) : (
          <ul className="divide-y">
            {runs.map((run) => (
              <li key={run.thread_id}>
                <Link
                  href={runHref(run)}
                  className="flex items-center gap-3 py-2.5 text-sm transition-colors hover:text-primary"
                >
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 text-xs ${
                      STATUS_CLS[run.status] ?? FALLBACK_CLS
                    }`}
                  >
                    {statusZh(run.status)}
                  </span>
                  <span className="min-w-0 flex-1 truncate">{run.label}</span>
                  {run.when ? (
                    <time dateTime={run.updated_at || run.created_at} className="shrink-0 text-xs text-muted-foreground">
                      {run.when}
                    </time>
                  ) : null}
                  <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs text-muted-foreground">
          进行中的运行排在前面。点开一条，运行中的看进度，已结束的看报告。
        </p>
      </CardContent>
    </Card>
  )
}
