import Link from 'next/link'
import type { MonthlyReport, MonthlyItem } from '@/lib/reviews-api'
import { researchZh } from '@/lib/research-zh'

export function OutcomeNote({ item }: { item: MonthlyItem }) {
  if (!item.outcome) return null
  function format(n?: string, difference = false) {
    if (n == null || !Number.isFinite(Number(n))) return '未提供'
    const ratio = item.unit === 'ratio'
    return (
      (Number(n) * (ratio ? 100 : 1)).toLocaleString('zh-CN', { maximumFractionDigits: 5 }) +
      (ratio ? (difference ? ' 个百分点' : '%') : (item.unit ?? ''))
    )
  }
  return (
    <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700">
      <p>
        {item.flip ? '结论更正 · ' : ''}
        {item.period} · {researchZh(item.outcome)} · 标准 {item.operator} {format(item.threshold)} · 实际{' '}
        {format(item.value)} · 差额 {format(item.difference, true)}
      </p>
      {item.handled_at && (
        <p>
          {new Date(item.handled_at).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' })} 处理 ·{' '}
          {item.reason}
        </p>
      )}
    </div>
  )
}

export function MonthlyBreakdown({ report }: { report: MonthlyReport }) {
  const { counts: c, patterns, completion, paper } = report
  if (!c) return null
  return (
    <section aria-label="本月证据与处理" className="space-y-3 text-sm leading-relaxed text-slate-700">
      <div className="grid grid-cols-2 gap-3 rounded-lg bg-slate-50 p-4 sm:grid-cols-4">
        {(
          [
            ['有效更新', c.updates],
            ['达标', c.met],
            ['未达', c.not_met],
            ['未决', c.unresolved],
          ] as const
        ).map(([k, v]) => (
          <div key={k}>
            <p className="text-xs">{k}</p>
            <p className="mt-1 text-lg font-semibold tabular-nums">{v} 项</p>
          </div>
        ))}
      </div>
      <p>
        按北京时间统计，覆盖 {c.coverage} 个跟踪项。新建 {c.initial} 条判断，修订 {c.revised}{' '}
        次。达标和未达仅统计可核对的经营结果。
      </p>
      <p>
        本月处理 {c.handled} 项，其中 {c.handled_old} 项来自此前月份。另有人工记录 {c.manual} 条，模拟偏差{' '}
        {paper ? paper.count + ' 条' : '暂无可用账本'}。
      </p>
      {paper?.examples.map((p, i) => (
        <Link key={i} className="mr-2 text-blue-700 underline" href={p.href}>
          {p.day} · {p.symbol}
        </Link>
      ))}
      <div className="rounded-lg border p-3">
        <h3 className="font-medium">重要更新后 7 日主动复查</h3>
        {completion?.eligible ? (
          <details className="mt-1">
            <summary className="cursor-pointer text-blue-700">
              已按时处理 {completion.completed} / {completion.eligible} 项
            </summary>
            {completion.observations.map((o) => (
              <Link key={o.id} className="mt-2 block underline" href={o.href}>
                {new Date(o.at).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' })} ·{' '}
                {o.completed ? '按时处理' : '未按时处理'}
                {o.elapsed_seconds !== null && ' · 耗时 ' + (o.elapsed_seconds / 3600).toFixed(1) + ' 小时'}
              </Link>
            ))}
          </details>
        ) : (
          <p>尚无可评估更新</p>
        )}
        <p className="mt-1 text-xs text-slate-600">
          每个自然周取本人首条有效更新，完整观察七天后计入触发月。仅浏览、暂缓和无理由的记录不计入完成。
        </p>
      </div>
      <details>
        <summary className="cursor-pointer font-medium">截至当月的近 12 个月记录</summary>
        {!!patterns?.length ? (
          patterns.map((g, i) => (
            <p key={i} className="mt-2">
              {researchZh(g.metric)} {g.operator} · {g.basis} · {g.periods} 个报告期，{g.total} 条记录中有{' '}
              {g.not_met} 条未达。
              <Link className="text-blue-700 underline" href={g.href}>
                核对原记录
              </Link>
            </p>
          ))
        ) : (
          <p>同一口径需至少 5 条记录，且跨 2 个报告期，才能汇总分布。</p>
        )}
        <p className="text-xs">未决或不满足条件的记录共 {report.excluded ?? 0} 条。仅描述已发生的结果。</p>
      </details>
    </section>
  )
}
