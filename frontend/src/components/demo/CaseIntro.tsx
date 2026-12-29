import Link from 'next/link'
import { ArrowRight, BookOpenCheck, ListChecks } from 'lucide-react'
import { Button } from '@/components/ui/button'

export function CaseIntro() {
  return (
    <section aria-label="投研体验" className="relative overflow-hidden rounded-2xl bg-slate-950 text-white">
      <div
        className="absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,_#1e4298,_transparent_70%)]"
        aria-hidden
      />
      <div className="relative grid items-center gap-6 p-5 sm:p-8 md:grid-cols-[1.25fr_1fr]">
        <div>
          <div className="flex items-center gap-2 text-xs font-medium text-blue-200">
            <BookOpenCheck className="h-4 w-4" />
            虚构案例 · 约 1 分钟
          </div>
          <h2 className="mt-3 text-xl font-semibold leading-snug tracking-tight sm:text-2xl">
            上次看好它的理由，还成立吗？
          </h2>
          <p className="mt-2 max-w-md text-sm leading-6 text-slate-200">
            先定下你对毛利率的预期，再打开下一份财报。看看股价和经营表现是否给出了相同的答案。
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button asChild className="bg-white text-blue-900 hover:bg-blue-50">
              <Link href="/demo/research">
                体验一次财报复查
                <ArrowRight className="ml-2 h-4 w-4" />
              </Link>
            </Button>
            <Link
              className="inline-flex items-center gap-1.5 rounded text-sm font-medium text-blue-100 hover:underline"
              href="/demo/strategy"
            >
              <ListChecks className="h-4 w-4" />
              看一次模拟偏差
            </Link>
          </div>
        </div>
        <div className="hidden rounded-xl border border-blue-200/20 bg-white/10 p-5 md:block">
          <div className="flex justify-between text-xs text-blue-100">
            <span>澄湖制造</span>
            <span>单季毛利率</span>
          </div>
          <div className="mt-4 flex items-end gap-4">
            {['31.8%', '32.1%', '?'].map((value, i) => (
              <div className="flex-1 text-center" key={value}>
                <div className="text-lg font-semibold tabular-nums">{value}</div>
                <div
                  aria-hidden
                  className={
                    i === 2
                      ? 'mt-2 h-12 rounded-t border border-dashed border-blue-200/70'
                      : 'mt-2 rounded-t bg-blue-300/80'
                  }
                  style={i < 2 ? { height: 1.5 * parseFloat(value) } : undefined}
                />
                <p className="mt-2 text-xs text-blue-100">第 {i + 1} 季度</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
