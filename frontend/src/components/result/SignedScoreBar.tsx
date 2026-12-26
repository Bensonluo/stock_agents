import { cn } from '@/lib/utils'

/** Widest score a bar reads, on either side of zero. */
const FULL_SCALE = 100

/**
 * A score from -100 to 100 drawn as a bar from a centre zero: a positive score
 * fills to the right, a negative one to the left. A bar from the left edge would
 * give a score of -65 a longer fill than a score of 20.
 */
export function SignedScoreBar({ score, className }: { score: number; className?: string }) {
  const clamped = Math.max(-FULL_SCALE, Math.min(FULL_SCALE, score))
  const half = (Math.abs(clamped) / FULL_SCALE) * 50
  const side = clamped > 0 ? '偏多' : clamped < 0 ? '偏空' : '中性'
  return (
    <div
      role="img"
      aria-label={`${side} ${Math.round(Math.abs(clamped))} / ${FULL_SCALE}`}
      className={cn('relative h-1.5 w-full overflow-hidden rounded-full bg-slate-100', className)}
    >
      <span aria-hidden className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
      {clamped !== 0 && (
        <span
          aria-hidden
          className={cn('absolute inset-y-0', clamped > 0 ? 'bg-blue-600' : 'bg-red-500')}
          style={
            clamped > 0
              ? { left: '50%', width: `${half}%` }
              : { right: '50%', width: `${half}%` }
          }
        />
      )}
    </div>
  )
}
