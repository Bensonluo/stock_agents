'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { bindingApi, type BindingOrigin } from '@/lib/binding-api'

export function BindingOriginCard({ accountId }: { accountId: string }) {
  const [source, setSource] = useState<BindingOrigin | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    let live = true
    bindingApi.origin(accountId).then((value) => { if (live) setSource(value) })
      .catch(() => { if (live) setError(true) })
    return () => { live = false }
  }, [accountId])
  if (error) return <p className="text-sm text-muted-foreground">暂时无法读取来源方案。</p>
  if (!source) return null
  return <section className="space-y-2 rounded-lg border p-4 text-sm">
    <Link href={`/plans/${encodeURIComponent(source.plan_id)}?version=${source.plan_version}`} className="font-semibold text-primary underline">
      来源方案 · {source.plan_name ?? '查看输入'} V{source.plan_version}
    </Link>
    <p>首次生效交易日 {source.first_effective_trading_day ?? '未知'}，后续方案版本不会自动修改本账户。</p>
    <details>
      <summary>账户适配差异</summary>
      {source.differences?.map((row) => <p key={row.field}>{row.effect} {String(row.plan_value)} → {String(row.account_value)}</p>) ?? '旧版本未保留适配差异。'}
    </details>
  </section>
}
