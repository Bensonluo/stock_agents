import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Notice } from '@/components/ui/notice'
import { request } from '@/lib/research-api'
import { keepFocusInside } from '@/lib/dialog-focus'

export type Dependents = {
  watch_items: { id: string; symbol: string }[]
  theses: number
  rules: number
  checks: number
}

type Props = {
  threadId: string
  /** What a reader knows the record by: its question, else its symbols. */
  record: string
  /** The control that opened the confirmation; focus returns to it when this closes. */
  triggerId: string
  onClose: () => void
  onDeleted: () => void
  dependents: Dependents
}

/** The id of the control that asks to delete a record, which focus returns to. */
export function deleteTriggerId(threadId: string) {
  return `history-delete-${threadId}`
}

/** What a reader knows a record by: its question, else its symbols, else its id. */
export function recordName(item: { query?: string | null; symbols: string[]; thread_id: string }) {
  return item.query || item.symbols.join('、') || item.thread_id
}

/**
 * Asks before a history record is deleted, once its dependents have been read.
 * Rendered only while it is open; the page keeps the dependents it fetched.
 */
export function DeleteRecordDialog({
  threadId,
  record,
  dependents,
  triggerId,
  onClose,
  onDeleted,
}: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // With nothing derived from the report, the two choices would remove the same thing.
  const hasDependents =
    dependents.watch_items.length > 0 ||
    dependents.theses + dependents.rules + dependents.checks > 0

  const close = () => {
    if (busy) return
    document.getElementById(triggerId)?.focus()
    onClose()
  }

  const confirmDelete = async (mode: 'report_only' | 'cascade') => {
    if (busy) return
    setError(null)
    setBusy(true)
    try {
      await request(`/history/${encodeURIComponent(threadId)}?mode=${mode}`, undefined, 'DELETE')
      onDeleted()
    } catch (e) {
      // Stated here, beside the choices, so the reader sees what went wrong without looking elsewhere.
      setError(e instanceof Error ? e.message : '删除历史记录失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !busy) close()
        keepFocusInside(e)
      }}
    >
      <div className="max-h-[90vh] w-full max-w-xl space-y-4 overflow-y-auto rounded-xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="space-y-1">
          <p className="text-xs font-medium tracking-widest text-red-700">删除后无法恢复</p>
          <h2 id="delete-dialog-title" className="text-lg font-semibold tracking-tight">
            删除报告及关联记录
          </h2>
        </div>
        <p className="text-sm text-slate-700">要删除的记录：{record}</p>
        {hasDependents ? (
          <>
            <p className="text-sm text-slate-700">
              关联跟踪：{dependents.watch_items.map((item) => item.symbol).join('、')}；理由 {dependents.theses} 条，
              条件 {dependents.rules} 条，检查 {dependents.checks} 条。
            </p>
            <div className="space-y-2 text-sm text-slate-700">
              <p>
                <span className="font-medium text-slate-900">仅删除报告</span>
                ：保留个人笔记，断开报告引用，缺证据的规则暂停。
              </p>
              <p>
                <span className="font-medium text-slate-900">连同派生记录一并删除</span>
                ：同时删除上面列出的关联个人记录。
              </p>
            </div>
          </>
        ) : (
          <p className="text-sm text-slate-700">这条记录没有关联的个人记录，删除的只有报告本身。</p>
        )}
        {error && (
          <Notice tone="error" role="alert">
            {error}
          </Notice>
        )}
        <div className="flex flex-wrap justify-end gap-3">
          <Button autoFocus variant="outline" disabled={busy} onClick={close}>
            取消
          </Button>
          <Button variant="destructive" disabled={busy} onClick={() => confirmDelete('report_only')}>
            仅删除报告
          </Button>
          {hasDependents && (
            <Button variant="destructive" disabled={busy} onClick={() => confirmDelete('cascade')}>
              连同派生记录一并删除
            </Button>
            )}
        </div>
      </div>
    </div>
  )
}
