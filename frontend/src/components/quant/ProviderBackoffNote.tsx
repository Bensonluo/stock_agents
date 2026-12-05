import { backoffLegs, isHeld, type BackoffLegView } from '@/lib/provider-backoff'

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
      aria-label="Provider back-off"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        Provider Back-off · {count(skipped, 'attempt')} skipped by this load ·{' '}
        {count(held, 'leg')} held when it ended
      </div>
      <ul className="space-y-0.5">
        {legs.map((leg) => (
          <li key={leg.name}>
            <span className="font-mono">{leg.name}</span>: {count(leg.skipped, 'attempt')} skipped
            {' · '}
            {viewText(leg.view)}
          </li>
        ))}
      </ul>
      {skipped > 0 && (
        <div>
          A skipped attempt was never made: for that symbol the history chain went on to its
          later legs, and a symbol no leg served is among the failed ones.
        </div>
      )}
    </div>
  )
}

function viewText(view: BackoffLegView): string {
  if (view === 'probing') return 'one probe call in flight when the load ended'
  return view === 'paused' ? 'paused when the load ended' : 'open again when the load ended'
}

function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`
}
