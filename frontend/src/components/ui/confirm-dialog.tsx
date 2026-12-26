'use client'

import { useId, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Notice } from '@/components/ui/notice'
import { keepFocusInside } from '@/lib/dialog-focus'

type Props = {
  title: string
  /** The sentence that states what the choice removes. */
  children: ReactNode
  confirmLabel: string
  /** The control that opened the confirmation; focus returns to it when this closes. */
  triggerId: string
  onClose: () => void
  /** What the confirmed choice does; a refusal it throws is stated inside the dialog. */
  onConfirm: () => void | Promise<void>
}

/** Asks before a choice that removes what a reader saved. Rendered only while it is open. */
export function ConfirmDialog({ title, children, confirmLabel, triggerId, onClose, onConfirm }: Props) {
  const titleId = useId()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const close = () => {
    if (busy) return
    document.getElementById(triggerId)?.focus()
    onClose()
  }

  const confirm = async () => {
    if (busy) return
    setError(null)
    setBusy(true)
    try {
      await onConfirm()
    } catch (e) {
      setError(e instanceof Error ? e.message : '操作失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !busy) close()
        keepFocusInside(e)
      }}
    >
      <div className="max-h-[90vh] w-full max-w-lg space-y-4 overflow-y-auto rounded-xl border border-slate-200 bg-white p-6 shadow-2xl">
        <h2 id={titleId} className="text-lg font-semibold tracking-tight">
          {title}
        </h2>
        <div className="text-sm text-slate-700">{children}</div>
        {error && (
          <Notice tone="error" role="alert">
            {error}
          </Notice>
        )}
        <div className="flex flex-wrap justify-end gap-3">
          <Button autoFocus variant="outline" disabled={busy} onClick={close}>
            取消
          </Button>
          <Button variant="destructive" disabled={busy} onClick={confirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  )
}
