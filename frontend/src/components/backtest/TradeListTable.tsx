import { buildRoundTrips, pairRoundTrips, roundTripLine, type RoundTrip } from '../../lib/trade-round-trips'
import { ScrollRegion } from '@/components/ui/scroll-region'

function sharesText(trip: RoundTrip): string {
  if (trip.shares === null) return '—'
  return trip.shares.toLocaleString('en-US', { maximumFractionDigits: 4 })
}

function returnText(trip: RoundTrip): string {
  if (trip.returnPct === null) return '—'
  return `${trip.returnPct >= 0 ? '+' : ''}${trip.returnPct.toFixed(2)}%`
}

function barsText(trip: RoundTrip): string {
  return trip.barsHeld === null ? '—' : String(Math.round(trip.barsHeld))
}

function excursionText(value: number | null): string {
  if (value === null) return '—'
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`
}

function cellText(trip: RoundTrip): string[] {
  const pnl =
    trip.pnl === null
      ? '—'
      : `${trip.pnl >= 0 ? '+' : ''}${trip.pnl.toLocaleString('en-US', {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })}`
  return [
    trip.entryDate,
    trip.exitDate === null ? '未平仓' : trip.closedAtEnd ? `${trip.exitDate} · 期末强平` : trip.exitDate,
    trip.entryPrice.toFixed(2),
    trip.exitPrice?.toFixed(2) ?? '—',
    sharesText(trip),
    pnl,
    returnText(trip),
    barsText(trip),
    excursionText(trip.runUpPct),
    excursionText(trip.drawdownPct),
  ]
}

/** The round trips of a backtest, latest first; nothing when the run made none. */
export function TradeListTable({ trades }: { trades: unknown }) {
  const trips = buildRoundTrips(trades)
  if (trips.length === 0) return null
  const roundTrips = pairRoundTrips(trades).length
  return (
    <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-xs" aria-label="成交回合">
        <caption className="px-3 py-2 text-left text-muted-foreground">
          {roundTripLine(trips, roundTrips)} · 盈亏已扣除买卖两侧的成交费用 · 浮盈浮亏是持有期间最高价、最低价相对入场开盘价的涨跌幅，未扣费用
        </caption>
        <thead className="bg-muted/50">
          <tr>
            <th scope="col" className="px-3 py-2 text-left font-medium">入场日</th>
            <th scope="col" className="px-2.5 py-2 text-left font-medium">出场日</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">入场价</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">出场价</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">股数</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">盈亏</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">收益率</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">持有 bar 数</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">最大浮盈</th>
            <th scope="col" className="px-2.5 py-2 text-right font-medium">最大浮亏</th>
          </tr>
        </thead>
        <tbody>
          {trips.map((trip) => (
            <tr key={`${trip.entryDate}-${trip.exitDate ?? 'open'}`} className="border-t border-border">
              {cellText(trip).map((text, i) => (
                <td
                  key={i}
                  className={`px-3 py-2 font-mono ${i >= 2 ? 'text-right' : ''} ${
                    i === 5 && trip.pnl !== null
                      ? trip.pnl >= 0
                        ? 'text-green-500'
                        : 'text-red-500'
                      : i < 2
                        ? 'text-muted-foreground'
                        : ''
                  }`}
                >
                  {text}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollRegion>
  )
}
