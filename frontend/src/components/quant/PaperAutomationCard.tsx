'use client'

import { useCallback, useEffect, useState } from 'react'
import { CalendarClock, Loader2, Play, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  QUANT_API,
  type LiveMarkResponse,
  type OMSAccountDetail,
  type PaperCycleResult,
  type PaperCycleRunRecord,
  type PaperCycleStatus,
  type PaperMandate,
  type QuantCatalog,
} from '@/lib/quant-api'
import {
  latestCycleResult,
  mandateRequestFromForm,
  mandateStatusLine,
  schedulerLine,
  type MandateFormState,
} from './automation-format'
import { CycleHistoryTable } from './CycleHistoryTable'
import { CycleReport, describeCorporateAction } from './CycleReport'
import { fmtMoney, fmtPct } from './format'
import { MandateEditor } from './MandateEditor'

// The scheduler trades without this panel's involvement, so its state is re-read at a
// fixed slow cadence while the tab is on screen: one small GET per minute, never a burst.
export const STATUS_POLL_MS = 60_000
export const HISTORY_LIMIT = 10

export interface PaperAutomationCardProps {
  catalog: QuantCatalog
  detail: OMSAccountDetail
  busy: boolean
  // The panel's single serialized-write and error surface: a task that throws is reported there.
  onBusy: (task: () => Promise<void>, fallback: string) => Promise<void>
  // Reloads the account after a write that touched its ledger.
  onChanged: () => Promise<void>
  // Mirrors a mandate this card just saved or removed into the panel's copy of the account.
  onMandateSaved: (mandate: PaperMandate | null) => void
}

function describeError(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback
}

const SECTION_HEADING =
  'text-xs font-semibold uppercase tracking-wide text-muted-foreground'

export function PaperAutomationCard({
  catalog,
  detail,
  busy,
  onBusy,
  onChanged,
  onMandateSaved,
}: PaperAutomationCardProps) {
  const accountId = detail.account.account_id
  const [status, setStatus] = useState<PaperCycleStatus | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [history, setHistory] = useState<PaperCycleRunRecord[]>([])
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)
  // The result of a run started here. It is kept apart from the scheduler status so the
  // outcome of a trade shows even when the status endpoint is unavailable.
  const [cycleResult, setCycleResult] = useState<PaperCycleResult | null>(null)
  const [liveMark, setLiveMark] = useState<LiveMarkResponse | null>(null)

  const refreshCycleTelemetry = useCallback(async (isCancelled: () => boolean) => {
    const [statusOutcome, historyOutcome] = await Promise.allSettled([
      QUANT_API.getCycleStatus(),
      QUANT_API.getCycleHistory({ limit: HISTORY_LIMIT }),
    ])
    if (isCancelled()) return
    if (statusOutcome.status === 'fulfilled') {
      setStatus(statusOutcome.value)
      setStatusError(null)
    } else {
      setStatusError(describeError(statusOutcome.reason, 'Failed to load the daily-cycle status'))
    }
    if (historyOutcome.status === 'fulfilled') {
      setHistory(historyOutcome.value.runs)
      setHistoryError(null)
    } else {
      setHistoryError(describeError(historyOutcome.reason, 'Failed to load daily-cycle history'))
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    const isCancelled = () => cancelled
    void refreshCycleTelemetry(isCancelled)
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refreshCycleTelemetry(isCancelled)
    }, STATUS_POLL_MS)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [refreshCycleTelemetry])

  const running = status?.running === true
  const latestReport = latestCycleResult(cycleResult, status?.last_result ?? null)
  const selectedRun = selectedRunId ? history.find((r) => r.run_id === selectedRunId) ?? null : null
  const displayedReport = selectedRun ? selectedRun.result : latestReport
  const hasPositions = detail.account.positions.length > 0

  const handleRunCycle = (payload: { account_id?: string }) =>
    onBusy(async () => {
      const result = await QUANT_API.runDailyCycle(payload)
      setCycleResult(result)
      setSelectedRunId(null)
      // The cycle re-values every holding at its close, so an earlier live mark no
      // longer describes the account.
      setLiveMark(null)
      await Promise.all([onChanged(), refreshCycleTelemetry(() => false)])
    }, 'Daily cycle failed')

  const handleLiveMark = () =>
    onBusy(async () => {
      const snapshot = await QUANT_API.markToMarketLive(accountId, {})
      setLiveMark(snapshot)
      await onChanged()
    }, 'Live mark-to-market failed')

  // Runs inside the panel's write surface, so a rejected form is reported exactly like
  // a rejected request instead of through a second, competing error area.
  const handleSaveMandate = (form: MandateFormState) =>
    onBusy(async () => {
      const outcome = mandateRequestFromForm(form)
      if ('error' in outcome) throw new Error(outcome.error)
      const saved = await QUANT_API.setMandate(accountId, outcome.request)
      onMandateSaved(saved.mandate)
      await onChanged()
    }, 'Failed to save the trading mandate')

  const handleRemoveMandate = () =>
    onBusy(async () => {
      const removed = await QUANT_API.deleteMandate(accountId)
      onMandateSaved(removed.mandate)
      await onChanged()
    }, 'Failed to remove the trading mandate')

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <CalendarClock className="h-4 w-4 text-primary" />
          Paper Trading Automation
        </CardTitle>
        <CardDescription>
          The daily cycle values every mandated account at its latest close and, on the
          mandate&apos;s schedule or right after a mandate is saved, trades toward a freshly
          computed signal. Simulated fills only — no real orders are routed.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <section aria-labelledby="pa-cycle-heading" className="space-y-3">
          <h3 id="pa-cycle-heading" className={SECTION_HEADING}>
            Daily Cycle
          </h3>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              disabled={busy || running}
              onClick={() => void handleRunCycle({})}
            >
              {busy ? (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              ) : (
                <Play className="mr-2 h-4 w-4" />
              )}
              Run Daily Cycle
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy || running}
              onClick={() => void handleRunCycle({ account_id: accountId })}
            >
              Run for This Account
            </Button>
          </div>
          <div className="space-y-1 text-sm text-muted-foreground">
            {status === null && statusError === null && <p>Loading scheduler status…</p>}
            {status !== null && <p>{schedulerLine(status.scheduler)}</p>}
            {statusError !== null && (
              <p className="text-destructive">Scheduler status unavailable: {statusError}</p>
            )}
            {running && <p className="text-foreground">A cycle is running.</p>}
            {displayedReport === null && status !== null && (
              <p>No daily cycle has been recorded yet.</p>
            )}
            {historyError !== null && (
              <p className="text-xs text-muted-foreground">
                Cycle audit history unavailable: {historyError}
              </p>
            )}
          </div>
          {displayedReport !== null && (
            <CycleReport
              result={displayedReport}
              headingPrefix={selectedRun ? 'Selected cycle' : 'Last cycle'}
              ariaLabel={selectedRun ? 'Selected daily cycle report' : 'Last daily cycle report'}
            />
          )}
          <CycleHistoryTable
            runs={history}
            selectedRunId={selectedRun?.run_id ?? null}
            onSelect={setSelectedRunId}
          />
        </section>

        <section aria-labelledby="pa-mark-heading" className="space-y-3">
          <h3 id="pa-mark-heading" className={SECTION_HEADING}>
            Live Mark-to-Market
          </h3>
          <p className="text-sm text-muted-foreground">
            Value every holding at its latest published close and record the snapshot. It is
            dated by the newest close, so it lands on the trading session the prices belong to.
          </p>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={busy || !hasPositions}
            onClick={() => void handleLiveMark()}
          >
            {busy ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <RefreshCw className="mr-2 h-4 w-4" />
            )}
            Mark to Market (Live)
          </Button>
          {!hasPositions && (
            <p className="text-xs text-muted-foreground">Nothing to mark — this account holds no positions.</p>
          )}
          {liveMark !== null && (
            <div role="status" className="space-y-1 text-sm">
              <p>
                Marked as of {liveMark.as_of} · equity {fmtMoney(liveMark.equity)} · drawdown{' '}
                {fmtPct(liveMark.drawdown)}
              </p>
              {liveMark.stale_symbols.length > 0 && (
                <ul className="text-xs text-muted-foreground">
                  {liveMark.stale_symbols.map((symbol) => (
                    <li key={symbol}>
                      Valued from an older close: {symbol} ({liveMark.mark_dates[symbol] ?? 'no date'})
                    </li>
                  ))}
                </ul>
              )}
              {(liveMark.corporate_actions?.length ?? 0) > 0 && (
                <ul className="text-xs text-muted-foreground">
                  {liveMark.corporate_actions?.map((action) => (
                    <li key={`${action.symbol}:${action.ex_date}:${action.action_type}`}>
                      {describeCorporateAction(action)}
                    </li>
                  ))}
                </ul>
              )}
              {liveMark.corporate_actions_unavailable && (
                <p className="text-xs text-muted-foreground">
                  Corporate-action lookup unavailable during live mark.
                </p>
              )}
            </div>
          )}
        </section>

        <section aria-labelledby="pa-mandate-heading" className="space-y-3">
          <h3 id="pa-mandate-heading" className={SECTION_HEADING}>
            Trading Mandate
          </h3>
          <p className="text-sm text-muted-foreground">{mandateStatusLine(detail.mandate)}</p>
          <p className="text-sm text-muted-foreground">
            Saving a mandate brings the account in line at the next daily cycle; after that it
            trades on its schedule.
          </p>
          <MandateEditor
            catalog={catalog}
            market={detail.account.market}
            mandate={detail.mandate}
            busy={busy}
            onSave={(form) => void handleSaveMandate(form)}
            onRemove={() => void handleRemoveMandate()}
          />
        </section>
      </CardContent>
    </Card>
  )
}
