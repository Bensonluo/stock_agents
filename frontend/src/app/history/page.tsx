'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { Loader2, RotateCcw } from 'lucide-react'
import Link from 'next/link'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { PageSkeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import {
  History, Search, FileText, ChevronLeft, ChevronRight, Trash2,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { API, type HistoryListItem, type HistoryStatsResponse } from '@/lib/utils'
import { loadErrorZh } from '@/lib/api-error'
import { Notice } from '@/components/ui/notice'
import { statusZh } from '@/lib/status'
import { request } from '@/lib/research-api'
import { useSlashToFocus } from '@/lib/search-shortcut'
import {
  DeleteRecordDialog,
  deleteTriggerId,
  recordName,
  type Dependents,
} from '@/components/history/DeleteRecordDialog'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

const PAGE_SIZE = 20

// 与状态徽章色系一致：completed 绿 / failed 红 / running 蓝 / 其余灰
const STATUS_BADGE_CLS: Record<string, string> = {
  completed: 'bg-green-500/10 text-green-700 border-green-500/30',
  failed: 'bg-red-500/10 text-red-600 border-red-500/30',
  running: 'bg-blue-500/10 text-blue-600 border-blue-500/30',
  degraded: 'bg-amber-500/10 text-amber-700 border-amber-500/30',
}

const badgeCls = (status: string) => STATUS_BADGE_CLS[(status || '').toLowerCase()] || 'bg-slate-500/10 text-slate-600 border-slate-500/30'

const formatDuration = (seconds: number) =>
  seconds < 60
    ? `${Math.round(seconds)} 秒`
    : `${Math.floor(seconds / 60)} 分 ${Math.round(seconds % 60)} 秒`

const formatDate = (iso: string) => {
  const d = new Date(iso)
  // To the minute: a list of runs does not need the second, and the line goes on to state the run time.
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString('zh-CN', {
        hour12: false,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
}

export default function HistoryPage() {
  const [items, setItems] = useState<HistoryListItem[]>([])
  const [keyword, setKeyword] = useState('')
  const [activeKeyword, setActiveKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  // The search field, which the bare slash key moves focus to.
  const searchRef = useRef<HTMLInputElement>(null)
  useSlashToFocus(searchRef)

  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [stats, setStats] = useState<HistoryStatsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  // The record whose deletion is being confirmed, with the dependents that were read for it.
  const [deleting, setDeleting] = useState<{ threadId: string; record: string; dependents: Dependents } | null>(null)
  // The record whose dependents are being read for its confirmation; its button then shows it is busy.
  const [openingDelete, setOpeningDelete] = useState<string | null>(null)

  // `st` is the status the list is read under; an empty one reads every record.
  const fetchList = useCallback(async (p: number, kw: string, st: string) => {
    setLoading(true)
    setError(null)
    try {
      if (kw) {
        // 搜索结果不分页(后端单次返回)，页码重置
        const res = await API.searchHistory(kw)
        setItems(res.items)
        setTotal(res.count)
        setHasMore(false)
        setPage(1)
      } else {
        const res = await API.getHistory(p, PAGE_SIZE, st)
        setItems(res.items)
        setTotal(res.total)
        setHasMore(res.has_more)
        setPage(res.page)
      }
    } catch (e) {
      setError(loadErrorZh(e, '加载历史记录失败'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchList(1, '', statusFilter)
  }, [fetchList, statusFilter])

  // 统计仅一次性拉取(页面级概览，不值得为此做轮询)
  useEffect(() => {
    API.getHistoryStats().then(setStats).catch(() => {})
  }, [])

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    const kw = keyword.trim()
    setActiveKeyword(kw)
    fetchList(1, kw, '')
  }

  const clearSearch = () => {
    setKeyword('')
    setActiveKeyword('')
    fetchList(1, '', statusFilter)
  }

  const gotoPage = (p: number) => fetchList(p, '', statusFilter)

  // Read off the total, so it agrees with the count beside it however many pages a search hides.
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))

  // A status is offered as a filter once it holds a record; the counts come from the same statistics.
  const statusChips = [
    { key: '', name: '全部', count: stats?.total_analyses ?? 0 },
    { key: 'completed', name: '已完成', count: stats?.completed ?? 0 },
    { key: 'failed', name: '失败', count: stats?.failed ?? 0 },
  ].filter((chip) => !chip.key || chip.count > 0)

  // react- 前缀的记录走 ReAct 视图(与首页 viewHistory 同一判别)，否则
  // /result 按管线视图渲染 ReAct 数据——形状对不上。
  const resultHref = (threadId: string) =>
    threadId.startsWith('react-')
      ? `/result?thread_id=${threadId}&mode=react`
      : `/result?thread_id=${threadId}`

  const handleDelete = async (threadId: string) => {
    if (deleting || openingDelete) return
    setOpeningDelete(threadId)
    try {
      const dependents = await request<Dependents>(`/history/${encodeURIComponent(threadId)}/dependents`)
      const item = items.find((entry) => entry.thread_id === threadId)
      setDeleting({ threadId, dependents, record: (item && recordName(item)) || threadId })
    } catch (e) {
      setError(e instanceof Error ? e.message : '读取关联记录失败')
    } finally {
      setOpeningDelete(null)
    }
  }

  const afterDelete = () => {
    setDeleting(null)
    fetchList(page, activeKeyword, statusFilter)
    API.getHistoryStats().then(setStats).catch(() => {})
  }

  return (
    <div className="container max-w-4xl space-y-6 px-4 py-6">
      {deleting && (
        <DeleteRecordDialog
          threadId={deleting.threadId}
          record={deleting.record}
          dependents={deleting.dependents}
          triggerId={deleteTriggerId(deleting.threadId)}
          onClose={() => setDeleting(null)}
          onDeleted={afterDelete}
        />
      )}
      <DocumentTitle title="历史记录" /><PageHeader
        eyebrow="个股"
        title="历史记录"
        description="历次个股研究都留在这里：回看完整报告，或按代码与问题检索过往研究。"
        icon={History}
      />

      {stats && (
        <p className="text-sm text-muted-foreground tabular-nums">
          共 {stats.total_analyses} 条记录 · 已完成 {stats.completed} · 失败 {stats.failed}
        </p>
      )}

      {!activeKeyword && (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="按状态筛选">
          {statusChips.map((chip) => (
            <button
              key={chip.key}
              type="button"
              aria-pressed={statusFilter === chip.key}
              disabled={loading}
              onClick={() => { setStatusFilter(chip.key); setPage(1) }}
              className={`rounded-full border px-3 py-1 text-sm tabular-nums disabled:opacity-50 ${statusFilter === chip.key ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'}`}
            >
              {chip.name} {chip.count}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={handleSearch} className="flex gap-2">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
          <Input
            ref={searchRef}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="搜索股票代码或研究问题…"
            className="pl-9 pr-20"
            aria-label="搜索历史"
          />
          {/* Stated to sighted readers; the shortcut itself is a convenience, the field works without it. */}
          <kbd aria-hidden className="pointer-events-none absolute right-3 hidden sm:block top-1/2 -translate-y-1/2 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-slate-500">
            按 / 搜索
          </kbd>
        </div>
        <Button type="submit" variant="outline" disabled={loading || !keyword.trim()}>
          搜索
        </Button>
        {activeKeyword && (
          <Button type="button" variant="ghost" onClick={clearSearch}>
            清除
          </Button>
        )}
      </form>

      {error && <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => fetchList(page, activeKeyword, statusFilter)}><RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />重试</Button>}>{error}</Notice>}

      {loading ? (
        <PageSkeleton cards={0} rows={6} />
      // A failed load is not an empty history: the list is left as it was and no empty state is drawn.
      ) : !error && items.length === 0 ? (
        <Card>
          <CardContent className="p-8 text-center space-y-3">
            <p className="text-muted-foreground">
              {activeKeyword
                ? `没有匹配「${activeKeyword}」的记录`
                : statusFilter === 'failed' ? '没有失败的记录'
                : statusFilter === 'completed' ? '还没有已完成的记录'
                : '暂无分析记录'}
            </p>
            <Button variant="outline" asChild>
              <Link href="/">开始新分析</Link>
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Card key={item.thread_id} className="hover:shadow-md transition-shadow">
              <CardContent className="px-4 py-3 flex items-center gap-4">
                {/* Two lines a reader scans down: the question, then what it asked of and when. */}
                <div className="flex-1 min-w-0 space-y-1">
                  <div className="flex items-center gap-2 min-w-0">
                    <Badge variant="outline" className={`shrink-0 text-xs border ${badgeCls(item.status)}`}>
                      {statusZh(item.status)}
                    </Badge>
                    <p className="text-sm font-medium text-foreground truncate">{item.query || '(无研究问题)'}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground tabular-nums">
                    {item.symbols.map((s) => (
                      <Badge key={s} variant="outline" className="px-1.5 py-0 font-mono text-xs text-muted-foreground">
                        {s}
                      </Badge>
                    ))}
                    <span>
                      {/* A record saved before a run time was kept states 0: said so, not as a run of no time. */}
                      {formatDate(item.created_at)}
                      {item.execution_time > 0
                        ? ` · 耗时 ${formatDuration(item.execution_time)}`
                        : ' · 耗时未记录'}
                    </span>
                  </div>
                </div>
                {item.status === 'completed' ? (
                  // A page of filled buttons each claimed to be the one action to take;
                  // the list's own action is the quiet one.
                  <Button asChild size="sm" variant="outline" className="shrink-0">
                    <Link href={resultHref(item.thread_id)}>
                      <FileText className="mr-1.5 h-4 w-4" />
                      查看报告
                      {/* Named for screen readers: twenty links otherwise read the same. */}
                      <span className="sr-only">：{recordName(item)}</span>
                    </Link>
                  </Button>
                ) : (
                  <span className="text-xs text-muted-foreground shrink-0">—</span>
                )}
                {/* Named for screen readers: the record, not the run id beside its link. */}
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0 text-muted-foreground hover:text-red-500"
                  onClick={() => handleDelete(item.thread_id)}
                  disabled={openingDelete !== null}
                  aria-label={`删除记录：${recordName(item)}`}
                  id={deleteTriggerId(item.thread_id)}
                  title="删除这条记录"
                >
                  {openingDelete === item.thread_id ? (
                    <Loader2 aria-hidden className="h-4 w-4 animate-spin" />
                  ) : (
                    <Trash2 aria-hidden className="h-4 w-4" />
                  )}
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {!activeKeyword && !error && !loading && items.length > 0 && (
        <div className="flex items-center justify-center gap-4 text-sm text-muted-foreground">
          <Button
            variant="outline"
            size="sm"
            disabled={page <= 1 || loading}
            onClick={() => gotoPage(page - 1)}
          >
            <ChevronLeft className="h-4 w-4" />
            上一页
          </Button>
          <span className="tabular-nums">第 {page} / {pageCount} 页 · 共 {total} 条</span>
          <Button
            variant="outline"
            size="sm"
            disabled={!hasMore || loading}
            onClick={() => gotoPage(page + 1)}
          >
            下一页
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      )}
    </div>
  )
}
