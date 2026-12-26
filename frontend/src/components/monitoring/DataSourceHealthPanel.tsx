'use client'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { dataSourceZh } from '@/lib/key-vocabulary'
import { relativeTime } from '@/lib/format'
import { providerErrorZh, providerStatusZh, providerTone, type ProviderTone } from '@/lib/verdicts'
import type { DataSourceHealthResponse } from '@/lib/utils'
import { DataSourceBackoffNote } from './DataSourceBackoffNote'
import { Database, RotateCcw } from 'lucide-react'
import { Notice } from '@/components/ui/notice'
import { Button } from '@/components/ui/button'

// The header's summary, the way a status page rolls its components up: the sources
// in a state other than healthy are counted, each state named; nothing is added
// while every source is healthy or not yet called.
export function sourceSummary(providers: Record<string, { ok: number; fallback: number; fail: number }>): string {
  const tones = Object.values(providers).map(providerTone)
  const down = tones.filter((tone) => tone === 'down').length
  const degraded = tones.filter((tone) => tone === 'degraded').length
  const parts = [
    down > 0 ? `不可用 ${down}` : '',
    degraded > 0 ? `部分失败 ${degraded}` : '',
  ].filter(Boolean)
  return [`${Object.keys(providers).length} 个源`, ...parts].join(' · ')
}

// The way a status page lists its components: what is down, then what is partly
// working, then what is healthy — each group in the order the response names.
export function sourcesInTroubleFirst(providers: DataSourceHealthResponse['providers']) {
  const rank: Record<ProviderTone, number> = { down: 0, degraded: 1, healthy: 2 }
  return Object.entries(providers).sort(
    ([, a], [, b]) => rank[providerTone(a)] - rank[providerTone(b)]
  )
}

const TONE_DOT: Record<ProviderTone, string> = {
  healthy: 'bg-green-500',
  degraded: 'bg-amber-500',
  down: 'bg-red-500',
}

// `failure` is passed only while no snapshot is held: a stale snapshot stays on screen instead.
export function DataSourceHealthPanel({
  health,
  failure,
  onRetry,
}: {
  health: DataSourceHealthResponse | null
  failure?: string | null
  onRetry?: () => void
}) {
  const providers = sourcesInTroubleFirst(health?.providers ?? {})
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm flex items-center justify-between">
          <span className="flex items-center gap-2">
            <Database className="h-4 w-4" />
            数据源健康
          </span>
          <Badge variant="outline">{sourceSummary(health?.providers ?? {})}</Badge>
        </CardTitle>
      </CardHeader>
      <CardContent>
        {failure ? (
          <Notice
            tone="error"
            role="alert"
            action={
              onRetry && (
                <Button type="button" variant="outline" size="sm" onClick={onRetry}>
                  <RotateCcw className="h-3.5 w-3.5" />
                  重试
                </Button>
              )
            }
          >
            {failure}
          </Notice>
        ) : providers.length === 0 ? (
          <p className="text-center py-4 text-sm text-muted-foreground">暂无记录</p>
        ) : (
          <div className="space-y-1">
            {providers.map(([name, stats]) => {
              const lastOk = relativeTime(stats.last_ok_at)
              return (
                <div key={name} className="py-1.5 border-b border-border/30 last:border-0">
                  <div className="flex items-center justify-between gap-3 text-xs">
                    <span className="flex items-center gap-2 min-w-0">
                      <span className={cn('inline-block w-2 h-2 rounded-full shrink-0', TONE_DOT[providerTone(stats)])} />
                      <span className="truncate" title={name}>{dataSourceZh(name)}</span>
                      <span className="text-muted-foreground shrink-0">{providerStatusZh(stats)}</span>
                    </span>
                    <span className="flex items-center gap-1.5 shrink-0">
                      <span className="text-green-700">成功 {stats.ok}</span>
                      <span className="text-muted-foreground">·</span>
                      <span className="text-amber-700">兜底 {stats.fallback}</span>
                      <span className="text-muted-foreground">·</span>
                      <span className="text-red-600">失败 {stats.fail}</span>
                      {lastOk && (
                        <>
                          <span className="text-muted-foreground">·</span>
                          <span className="text-muted-foreground">上次成功 {lastOk}</span>
                        </>
                      )}
                    </span>
                  </div>
                  {stats.last_error && (
                    <p className="mt-1 text-xs text-red-600/80 truncate" title={stats.last_error}>
                      最近错误：{providerErrorZh(stats.last_error)}
                    </p>
                  )}
                </div>
              )
            })}
          </div>
        )}
        <DataSourceBackoffNote backoff={health?.backoff} />
        <p className="pt-2 text-xs text-muted-foreground">进程内计数，重启后清零</p>
      </CardContent>
    </Card>
  )
}
