'use client'

import { backoffLegs, isHeld, secondsUntil, type BackoffLeg } from '@/lib/provider-backoff'
import { dataSourceZh } from '@/lib/key-vocabulary'

const NOTE_LABEL = '线路退避'

/**
 * The history legs the provider back-off holds or has skipped attempts for, each
 * with how long its pause has to run and how many attempts it has skipped. The page
 * polls the snapshot, so the time left is as of the latest poll. Renders nothing
 * while no leg has been paused since the backend started.
 */
export function DataSourceBackoffNote({ backoff }: { backoff?: unknown }) {
  const legs = backoffLegs(backoff)
  if (legs.length === 0) return null

  const now = Date.now()
  const held = legs.filter(isHeld).length
  return (
    <div role="note" aria-label={NOTE_LABEL} className="mt-3 space-y-1.5">
      <div className="text-xs font-medium text-foreground">
        {NOTE_LABEL} · {held > 0 ? `${held} 条暂停或探测中` : '暂停过的线路已恢复'}
      </div>
      <ul className="space-y-1.5">
        {legs.map((leg) => (
          <li key={leg.name} className="text-xs">
            <div className="flex items-center justify-between gap-3">
              <span className="truncate" title={leg.name}>{dataSourceZh(leg.name)}</span>
              <span className="shrink-0 text-muted-foreground">累计跳过 {leg.skipped} 次</span>
            </div>
            <div className={isHeld(leg) ? 'text-amber-700' : 'text-muted-foreground'}>
              {backoffLegStatus(leg, now)}
            </div>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">
        连续遇到限流或连接错误的线路会被暂停，到期后放行一次探测；期间由后续线路兜底。
      </p>
    </div>
  )
}

function backoffLegStatus(leg: BackoffLeg, now: number): string {
  if (leg.view === 'probing') return '探测中，已放行一次调用'
  if (leg.view === 'reopened') return '已恢复'
  const left = secondsUntil(leg.pausedUntil, now)
  if (left === null || left <= 0) return '暂停已到期，下次调用时探测一次'
  // Every probe that fails lengthens the next pause, so the first wait is not the whole story.
  const lengthened = leg.escalations > 0 ? `（已加长 ${leg.escalations} 次）` : ''
  return `暂停中，${durationText(left)}探测一次${lengthened}`
}

function durationText(seconds: number): string {
  if (seconds < 60) return '不到 1 分钟后'
  const minutes = Math.ceil(seconds / 60)
  if (minutes < 60) return `约 ${minutes} 分钟后`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return `约 ${hours} 小时${rest > 0 ? ` ${rest} 分钟` : ''}后`
}
