'use client'

import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { ArrowLeft, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

const origins: Record<string, string> = {
  inbox: '待办',
  watchlist: '我的跟踪',
  portfolio: '我的组合',
  paper: '模拟盘',
  plans: '研究方案',
  reviews: '复盘',
  research: '个股研究',
  quant: '选股策略',
  history: '历史记录',
}

export function CaseFrame({
  title,
  steps,
  step,
  reset,
  children,
}: {
  title: string
  steps: string[]
  step: number
  reset: () => void
  children: React.ReactNode
}) {
  const from = useSearchParams().get('from') || ''
  const known = Object.hasOwn(origins, from)
  return (
    <div className="container max-w-3xl space-y-5 px-4 py-5">
      <DocumentTitle title={title} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          className="inline-flex items-center gap-1 text-sm text-blue-700 hover:underline"
          href={known ? '/' + from : '/'}
        >
          <ArrowLeft className="h-4 w-4" />
          返回{known ? origins[from] : '工作台'}
        </Link>
        <Button size="sm" variant="ghost" onClick={reset}>
          <RotateCcw className="mr-2 h-4 w-4" />
          重新体验
        </Button>
      </div>
      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <header className="bg-gradient-to-br from-slate-950 to-blue-900 p-5 text-white sm:p-7">
          <p className="text-xs text-blue-100">虚构案例　/　仅本次体验，不写入个人记录</p>
          <h1 className="mt-2 text-xl font-semibold sm:text-2xl">{title}</h1>
          <ol className="mt-5 flex gap-2">
            {steps.map((s, i) => (
              <li
                key={s}
                aria-current={step === i ? 'step' : undefined}
                className={`flex-1 border-t-2 pt-2 text-xs sm:text-sm ${i <= step ? 'border-sky-300 text-white' : 'border-white/30 text-blue-200'}`}
              >
                0{i + 1} {s}
              </li>
            ))}
          </ol>
        </header>
        <section aria-live="polite" className="space-y-5 p-5 text-sm leading-relaxed sm:p-7">
          {children}
        </section>
      </div>
    </div>
  )
}

export function CaseFigures({ items }: { items: [string, string][] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-4 sm:grid-cols-3">
      {items.map(([key, value]) => (
        <div key={key}>
          <dt className="text-xs text-slate-600">{key}</dt>
          <dd className="mt-1 text-base font-semibold tabular-nums sm:text-lg">{value}</dd>
        </div>
      ))}
    </dl>
  )
}
