import { readTradeStats, tradeStatReadings } from '../../lib/trade-stats'
import { ScrollRegion } from '@/components/ui/scroll-region'

interface TradeStatsTableProps {
  stats: unknown
  /** The stock the run is about: its own price unit signs the amounts. */
  symbol?: string
}

/** A run's trade distribution: counts, averages, the largest win and loss, buy-and-hold. */
export function TradeStatsTable({ stats, symbol = 'AAPL' }: TradeStatsTableProps) {
  const readings = tradeStatReadings(readTradeStats(stats), symbol)
  if (readings.length === 0) return null

  // A definition that sits on a row's hover text is out of reach on a phone, so the defined
  // rows are listed again under the table in a disclosure a reader opens (WCAG 1.3.1: the
  // explanation in text, not only in a tooltip).
  const defined = readings.filter((reading) => reading.title)
  return (
    <>
    <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-xs" aria-label="交易分析">
        <caption className="px-3 py-2 text-left text-muted-foreground">
          交易分析 · 盈亏金额已扣除买卖两侧的成交费用 · 买入持有收益是期末收盘价相对期初收盘价的涨跌幅，未扣费用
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
    </ScrollRegion>
    {defined.length > 0 && (
      <details className="mt-2 rounded-lg border border-border px-3 py-2 text-xs text-muted-foreground">
        <summary className="cursor-pointer font-medium text-foreground">指标说明 · {defined.length} 项</summary>
        <dl className="mt-2 space-y-1.5">
          {defined.map((reading) => (
            <div key={reading.label} className="grid gap-1 sm:grid-cols-[10rem_1fr] sm:gap-3">
              <dt className="font-medium text-foreground">{reading.label}</dt>
              <dd>{reading.title}</dd>
            </div>
          ))}
        </dl>
      </details>
    )}
    </>
  )
}
