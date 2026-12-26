import * as React from 'react'
import { AlertCircle, CheckCircle2, Info, TriangleAlert, type LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'

export type NoticeTone = 'info' | 'success' | 'warning' | 'error'

const TONES: Record<NoticeTone, { box: string; icon: LucideIcon }> = {
  info: { box: 'border-blue-200 bg-blue-50 text-blue-800', icon: Info },
  success: { box: 'border-emerald-200 bg-emerald-50 text-emerald-800', icon: CheckCircle2 },
  warning: { box: 'border-amber-200 bg-amber-50 text-amber-900', icon: TriangleAlert },
  error: { box: 'border-red-200 bg-red-50 text-red-700', icon: AlertCircle },
}

/** A one-line message box for status, refusal and guidance copy, with an optional way forward. */
export function Notice({
  tone = 'info',
  role,
  className,
  action,
  children,
}: {
  tone?: NoticeTone
  role?: 'alert' | 'status'
  className?: string
  action?: React.ReactNode
  children: React.ReactNode
}) {
  const { box, icon: Icon } = TONES[tone]
  return (
    <div role={role} className={cn('flex items-start gap-2 rounded-lg border p-3 text-sm', box, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0 flex-1 break-words">{children}</div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}
