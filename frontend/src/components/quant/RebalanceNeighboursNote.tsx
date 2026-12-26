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
    <div role="note" aria-label="调仓频率对照" className="rounded-lg border p-3 text-xs space-y-2">
      <p className="font-medium">{rebalanceNeighboursTitle(reading)}</p>
      <table className="w-full text-left">
        <thead>
          <tr className="text-muted-foreground">
            <th scope="col" className="font-normal py-1">调仓频率</th>
            <th scope="col" className="font-normal py-1 text-right">夏普比率</th>
            <th scope="col" className="font-normal py-1 text-right">累计收益</th>
          </tr>
        </thead>
        <tbody>
          {reading.rows.map((row) => (
            <tr key={row.frequency} className={row.frequency === reading.run ? 'font-medium' : undefined}>
              <td className="py-1">
                {rebalanceNeighbourLabel(row.frequency)}
                {row.frequency === reading.run ? '（本次）' : ''}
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
