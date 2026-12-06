import { Badge } from '@/components/ui/badge'
import type {
  AppliedCorporateActionSummary,
  PaperCycleAccountReport,
  PaperCycleResult,
  PaperCycleStatusKind,
} from '@/lib/quant-api'
import { paperCapitalFitLine, readPaperCapitalFit } from '@/lib/capital-fit'
import {
  paperBlockedOrderLines,
  paperBlockedOrdersLine,
  paperBlockedOrdersListedLine,
  readPaperBlockedOrders,
} from '@/lib/blocked-orders'
import { paperLotFitLine, paperMinimumTradeLine, readPaperLotFit } from '@/lib/lot-fit'
import { cycleSummaryLine, describeCycleReason } from './automation-format'
import { cycleDataLines } from './cycle-data'
import { fmtMoney, fmtPct } from './format'

export function describeCorporateAction(action: AppliedCorporateActionSummary): string {
  if (action.action_type === 'split') {
    const shareSign = action.share_delta >= 0 ? '+' : ''
    const cil = action.cash_delta > 0 ? `, +${fmtMoney(action.cash_delta)} cash-in-lieu` : ''
    return `Corporate action: ${action.symbol} split ${action.value}x (${shareSign}${action.share_delta} shares${cil})`
  }
  return `Corporate action: ${action.symbol} dividend ${action.value.toFixed(4)}/sh (+${fmtMoney(action.cash_delta)} cash)`
}

// A report with many accounts is cut rather than scrolled through; the summary line
// above the table always covers every account, so nothing is hidden from the counts.
const MAX_REPORT_ROWS = 12

const STATUS_VARIANT: Record<
  PaperCycleStatusKind,
  'default' | 'secondary' | 'outline' | 'destructive'
> = {
  marked: 'secondary',
  rebalanced: 'default',
  skipped: 'outline',
  failed: 'destructive',
}

// The server's timestamp to the second, in a form that reads as a wall-clock time.
function timestamp(ranAt: string): string {
  return ranAt.replace('T', ' ').slice(0, 19)
}

/** Plain-language lines for one account's outcome, most important first. */
function reportNotes(report: PaperCycleAccountReport): string[] {
  const notes: string[] = []
  const reason = describeCycleReason(report.reason)
  if (reason !== '') notes.push(reason)
  if (report.as_of !== null) notes.push(`as of ${report.as_of}`)
  if (report.fills > 0 || report.rejected > 0) {
    notes.push(`${report.fills} filled, ${report.rejected} blocked by the pre-trade risk gate`)
  }
  // The fit ran before the lot reading was taken, so its line comes first.
  const capitalFit = paperCapitalFitLine(readPaperCapitalFit(report.capital_fit))
  if (capitalFit !== '') notes.push(capitalFit)
  const lotFit = paperLotFitLine(readPaperLotFit(report.lot_fit))
  if (lotFit !== '') notes.push(lotFit)
  const minimum = paperMinimumTradeLine(readPaperLotFit(report.lot_fit))
  if (minimum !== '') notes.push(minimum)
  // The orders the minimum trade amount held back, each named apart from an order the
  // pre-trade risk gate blocked.
  const heldBack = readPaperBlockedOrders(report.blocked_orders)
  const heldBackSummary = paperBlockedOrdersLine(heldBack)
  if (heldBackSummary !== '') notes.push(heldBackSummary)
  notes.push(...paperBlockedOrderLines(heldBack))
  const heldBackListed = paperBlockedOrdersListedLine(heldBack)
  if (heldBackListed !== '') notes.push(heldBackListed)
  if (report.rebalance_trigger === 'mandate_saved') {
    notes.push('Built to match the saved mandate, outside its rebalance schedule.')
  }
  if (report.nav !== null) {
    notes.push(`equity ${fmtMoney(report.nav.equity)} · drawdown ${fmtPct(report.nav.drawdown)}`)
  }
  const scale = report.signal_meta.drawdown_scale
  if (typeof scale === 'number' && Number.isFinite(scale) && scale < 1) {
    notes.push(`risk scaled to ${fmtPct(scale, 0)} of target`)
  }
  if (report.stale_symbols.length > 0) {
    notes.push(`Valued from an older close: ${report.stale_symbols.join(', ')}`)
  }
  if (report.missing_symbols.length > 0) {
    notes.push(
      `No market mark, kept at the last stored price: ${report.missing_symbols.join(', ')}`
    )
  }
  if (report.blocked_symbols.length > 0) {
    notes.push(`Left untraded, no execution price: ${report.blocked_symbols.join(', ')}`)
  }
  for (const action of report.corporate_actions ?? []) {
    notes.push(describeCorporateAction(action))
  }
  if (report.corporate_actions_unavailable) {
    notes.push('Corporate-action feed unavailable during this cycle.')
  }
  if (report.drawdown_breach) notes.push('Drawdown reached the mandate kill-switch level.')
  // Last: what the day was built on is read once the account's own outcome is.
  notes.push(...cycleDataLines(report.signal_meta))
  return notes
}

export function CycleReport({
  result,
  headingPrefix = 'Last cycle',
  ariaLabel = 'Last daily cycle report',
}: {
  result: PaperCycleResult
  headingPrefix?: string
  ariaLabel?: string
}) {
  const rows = result.accounts.slice(0, MAX_REPORT_ROWS)
  const hidden = result.accounts.length - rows.length
  const heading =
    result.as_of !== null
      ? `${headingPrefix} ${timestamp(result.ran_at)} · as of ${result.as_of}`
      : `${headingPrefix} ${timestamp(result.ran_at)}`

  return (
    <section
      aria-label={ariaLabel}
      className="rounded-lg border border-border bg-muted/30 p-3 space-y-2 text-xs"
    >
      <div className="font-semibold text-foreground">{heading}</div>
      <div className="text-muted-foreground">{cycleSummaryLine(result.summary)}</div>
      {result.error !== undefined && (
        <div className="font-mono text-destructive break-words">{result.error}</div>
      )}
      {rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-muted/50">
              <tr>
                <th className="px-3 py-2 text-left font-medium">Account</th>
                <th className="px-2.5 py-2 text-left font-medium">Status</th>
                <th className="px-2.5 py-2 text-left font-medium">Detail</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((report) => (
                <tr key={report.account_id} className="border-t border-border align-top">
                  <td className="px-3 py-2 font-mono">{report.account_id}</td>
                  <td className="px-2.5 py-2">
                    <Badge variant={STATUS_VARIANT[report.status] ?? 'outline'}>{report.status}</Badge>
                  </td>
                  <td className="px-2.5 py-2">
                    <ul className="space-y-1">
                      {reportNotes(report).map((note) => (
                        <li key={note}>{note}</li>
                      ))}
                      {report.error !== null && (
                        <li className="font-mono text-destructive break-words">{report.error}</li>
                      )}
                      {report.rejected_orders.map((order, index) => (
                        <li key={`${index}:${order.symbol}`} className="font-mono text-destructive">
                          BLOCKED {order.side.toUpperCase()} {order.shares} {order.symbol}:{' '}
                          {order.violations.join('; ')}
                        </li>
                      ))}
                    </ul>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {hidden > 0 && (
        <div className="text-muted-foreground">
          Showing {rows.length} of {result.accounts.length} accounts.
        </div>
      )}
    </section>
  )
}
