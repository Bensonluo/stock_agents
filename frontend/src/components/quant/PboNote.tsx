import { pboVerdict, readPbo } from '@/lib/pbo'

interface PboNoteProps {
  result: unknown
}

/**
 * The probability of backtest overfitting a walk-forward read, when the request
 * asked for it. A result that states none shows nothing.
 */
export function PboNote({ result }: PboNoteProps) {
  const reading = readPbo(result)
  if (!reading) return null
  return (
    <div role="note" aria-label="Probability of backtest overfitting" className="rounded-lg border p-3 text-xs space-y-1">
      <p className="font-medium">
        Probability of Backtest Overfitting · {(reading.pbo * 100).toFixed(1)}% ({reading.combinations} splits)
      </p>
      <p className="text-muted-foreground">{pboVerdict(reading)}</p>
    </div>
  )
}
