import { readTradeStats, tradeStatReadings } from '../../lib/trade-stats'

interface TradeStatsTableProps {
  stats: unknown
}

/** A run's trade distribution: counts, averages, the largest win and loss, buy-and-hold. */
export function TradeStatsTable({ stats }: TradeStatsTableProps) {
  const readings = tradeStatReadings(readTradeStats(stats))
  if (readings.length === 0) return null

  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-xs" aria-label="TradeStats">
        <caption className="px-3 py-2 text-left text-muted-foreground">
          交易分析 · 盈亏金额已扣除买卖两侧的成交费用 · 买入持有收益是期末收盘价相对期初收盘价的涨跌幅,未扣费用
        </caption>
        <tbody>
          {readings.map((reading) => (
            <tr key={reading.label} className="border-t border-border" title={reading.title}>
              <th
                scope="row"
                className="w-full px-3 py-2 text-left font-medium whitespace-nowrap"
              >
                {reading.label}
              </th>
              <td className="px-3 py-2 text-right font-mono tabular-nums whitespace-nowrap">
                {reading.value}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
