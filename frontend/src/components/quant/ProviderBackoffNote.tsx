import { backoffLegs, isHeld, type BackoffLegView } from '@/lib/provider-backoff'
import { dataSourceZh } from '@/lib/key-vocabulary'

interface ProviderBackoffNoteProps {
  backoff?: unknown
}

/**
 * States what the provider back-off did while a load fetched its histories: the
 * attempts it skipped, and the legs still held when the load ended. A `note`, not a
 * `status`: the two notes beside it already use that role, and each has to stay
 * findable on its own. Every fact is as of that load, so nothing here counts down;
 * the next run states its own.
 */
export function ProviderBackoffNote({ backoff }: ProviderBackoffNoteProps) {
  const legs = backoffLegs(backoff)
  if (legs.length === 0) return null

  const skipped = legs.reduce((sum, leg) => sum + leg.skipped, 0)
  const held = legs.filter(isHeld).length
  return (
    <div
      role="note"
      aria-label="数据源退避"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        数据源退避 · 本次加载跳过 {count(skipped, '次')} · {count(held, '条')}仍暂停
      </div>
      <ul className="space-y-0.5">
        {legs.map((leg) => (
          <li key={leg.name}>
            <span title={leg.name}>{dataSourceZh(leg.name)}</span>：跳过 {count(leg.skipped, '次')}
            {' · '}
            {viewText(leg.view)}
          </li>
        ))}
      </ul>
      {skipped > 0 && (
        <div>
          被跳过的请求没有发出：这些股票的历史行情改由后面的数据源提供，没有数据源提供行情的股票计入未加载。
        </div>
      )}
    </div>
  )
}

function viewText(view: BackoffLegView): string {
  if (view === 'probing') return '结束时正在试探一次'
  return view === 'paused' ? '结束时仍暂停' : '结束时已恢复'
}

function count(n: number, noun: string): string {
  return `${n} ${noun}`
}
