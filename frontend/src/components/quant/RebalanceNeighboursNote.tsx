import { rebalanceNeighboursTitle, rebalanceNeighboursVerdict, readRebalanceNeighbours, rebalanceNeighbourLabel } from '@/lib/rebalance-neighbours'

interface RebalanceNeighboursNoteProps {
  result: unknown
}

/**
 * The same backtest read at each rebalance frequency, when the request asked for the
 * reading. A result that states none shows nothing.
 */
export function RebalanceNeighboursNote({ result }: RebalanceNeighboursNoteProps) {
  const reading = readRebalanceNeighbours(result)
  if (!reading) return null
  return (
    <div role="note" aria-label="Rebalance neighbours" className="rounded-lg border p-3 text-xs space-y-2">
      <p className="font-medium">{rebalanceNeighboursTitle(reading)}</p>
      <table className="w-full text-left">
        <thead>
          <tr className="text-muted-foreground">
            <th className="font-normal py-1">Rebalance</th>
            <th className="font-normal py-1 text-right">Sharpe</th>
            <th className="font-normal py-1 text-right">Total return</th>
          </tr>
        </thead>
        <tbody>
          {reading.rows.map((row) => (
            <tr key={row.frequency} className={row.frequency === reading.run ? 'font-medium' : undefined}>
              <td className="py-1">
                {rebalanceNeighbourLabel(row.frequency)}
                {row.frequency === reading.run ? ' (this run)' : ''}
              </td>
              <td className="py-1 text-right">{row.sharpe.toFixed(2)}</td>
              <td className="py-1 text-right">{(row.totalReturn * 100).toFixed(1)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-muted-foreground">{rebalanceNeighboursVerdict(reading)}</p>
    </div>
  )
}
