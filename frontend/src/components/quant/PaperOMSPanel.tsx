'use client'

import { inactiveReasonZh, sleeveNamer } from '@/lib/sleeve-names'
import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, Loader2, Play, RotateCcw, Shield } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import {
  QUANT_API,
  defaultStrategyIds,
  weightFreeAllocationMethods,
  type OMSAccount,
  type OMSAccountDetail,
  type OMSRebalanceResponse,
  type PaperMandate,
  type QuantCatalog,
} from '@/lib/quant-api'
import { backoffInSignalMeta } from '@/lib/provider-backoff'
import { SELECTION_BUFFER_BOUNDS, readSelectionBuffer } from '@/lib/selection-buffer'
import { fmtMoney, fmtPct } from './format'
import { PaperCapitalFitNote } from './CapitalFitNote'
import { FitTargetCheckbox } from './FitTargetCheckbox'
import { IndexMembershipNote } from './IndexMembershipNote'
import { PaperLotFitNote } from './PaperLotFitNote'
import { PaperBlockedOrdersNote } from './PaperBlockedOrdersNote'
import { PaperMinimumTradeNote } from './MinimumTradeNote'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { UniverseSelect } from './UniverseSelect'
import { PaperAutomationCard } from './PaperAutomationCard'
import { PaperPerformanceCard } from './PaperPerformanceCard'
import { membershipInSignalMeta } from './universe-options'
import { ResearchLinks } from './ResearchLinks'
import Link from 'next/link'
import { BindingOriginCard } from '@/components/paper/BindingOriginCard'
import { RunTrace } from '@/components/paper/RunTrace'
import { DeviationsView } from '@/components/paper/DeviationsView'
import { SectionJumps } from '@/components/layout/SectionJumps'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { allocationMethodZh } from '@/lib/allocation-method-zh'
import { groupDigits } from '@/lib/format'
import { ChosenDescriptions } from './ChosenDescriptions'
import { marketZh, recommendationZh } from '@/lib/key-vocabulary'

const ACCOUNT_MARKETS: ReadonlyArray<{ value: 'us' | 'cn' | 'hk'; label: string }> = [
  { value: 'us', label: '美股' },
  { value: 'cn', label: 'A 股' },
  { value: 'hk', label: '港股' },
]

const MARKET_CURRENCY: Record<string, string> = { us: 'USD', cn: 'CNY', hk: 'HKD' }

const NAV_TABLE_ROWS = 20
const FILLS_TABLE_ROWS = 20
const ACTIONS_TABLE_ROWS = 20
const TARGET_WEIGHT_CHIPS = 12

function describeError(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback
}

function todayLocalIso(): string {
  const now = new Date()
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}

function pnlClass(value: number): string {
  return value >= 0 ? 'text-green-700' : 'text-red-600'
}

export function PaperOMSPanel({ catalog }: { catalog: QuantCatalog }) {
  const universeIds = Object.keys(catalog.universes)
  const nameOf = sleeveNamer(catalog.strategies)
  // A live-signal rebalance carries no fixed sleeve weights, so "static" is not offered.
  const allocationMethods = weightFreeAllocationMethods(catalog.allocation_methods)
  const [accounts, setAccounts] = useState<OMSAccount[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [detail, setDetail] = useState<OMSAccountDetail | null>(null)
  const [loadingAccounts, setLoadingAccounts] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lastReport, setLastReport] = useState<OMSRebalanceResponse | null>(null)
  // The column holding the account's sections; the in-page links read their titles off it.
  const sectionsRef = useRef<HTMLDivElement>(null)

  const [newAcctId, setNewAcctId] = useState('')
  const [newAcctName, setNewAcctName] = useState('')
  const [newAcctCash, setNewAcctCash] = useState('1000000')
  const [newAcctMarket, setNewAcctMarket] = useState<(typeof ACCOUNT_MARKETS)[number]['value']>('us')

  const [rebalanceId, setRebalanceId] = useState('')
  const [universe, setUniverse] = useState(universeIds[0] ?? '')
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>(
    defaultStrategyIds(catalog.strategies)
  )
  const [allocationMethod, setAllocationMethod] = useState(
    allocationMethods.includes('risk_parity') ? 'risk_parity' : (allocationMethods[0] ?? 'equal')
  )
  const [fitTargetToCapital, setFitTargetToCapital] = useState(true)
  const [selectionBuffer, setSelectionBuffer] = useState('0')

  const toggleStrategy = (id: string) => {
    setSelectedStrategies((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    )
  }

  // The idempotency key defaults to today's date, set after mount: deriving it during
  // render would make the server and browser markup disagree around midnight.
  useEffect(() => {
    setRebalanceId(`reb-${todayLocalIso()}`)
  }, [])

  const loadDetail = useCallback(async (accountId: string) => {
    const fresh = await QUANT_API.getAccountDetail(accountId)
    setDetail(fresh)
  }, [])

  const refreshAccounts = useCallback(
    async (preferId?: string) => {
      setLoadingAccounts(true)
      try {
        const { accounts: list } = await QUANT_API.listAccounts()
        setAccounts(list)
        const targetId =
          preferId && list.some((a) => a.account_id === preferId)
            ? preferId
            : (list[0]?.account_id ?? '')
        setSelectedId(targetId)
        if (targetId) {
          await loadDetail(targetId)
        } else {
          setDetail(null)
        }
      } finally {
        setLoadingAccounts(false)
      }
    },
    [loadDetail]
  )

  useEffect(() => {
    void refreshAccounts(new URLSearchParams(window.location.search).get('account_id') ?? undefined).catch((err: unknown) =>
      setError(describeError(err, '加载模拟盘账户失败'))
    )
  }, [refreshAccounts])

  // Serializes every ledger write from this panel: one in-flight request at a time,
  // with a single error surface so a failure is never swallowed.
  const runBusy = useCallback(async (task: () => Promise<void>, fallback: string) => {
    setBusy(true)
    setError(null)
    try {
      await task()
    } catch (err) {
      setError(describeError(err, fallback))
    } finally {
      setBusy(false)
    }
  }, [])

  const handleSelectAccount = (accountId: string) => {
    setSelectedId(accountId)
    setLastReport(null)
    setError(null)
    void loadDetail(accountId).catch((err: unknown) =>
      setError(describeError(err, '读取账户明细失败'))
    )
  }

  const handleCreateAccount = (e: React.FormEvent) => {
    e.preventDefault()
    const cash = Number.parseFloat(newAcctCash)
    if (!newAcctId.trim() || !newAcctName.trim() || !Number.isFinite(cash) || cash <= 0) {
      setError('请填写账户编号、账户名称和正数的初始资金。')
      return
    }
    void runBusy(async () => {
      const created = await QUANT_API.createAccount({
        account_id: newAcctId.trim(),
        name: newAcctName.trim(),
        initial_cash: cash,
        market: newAcctMarket,
      })
      await refreshAccounts(created.account_id)
    }, '新建模拟盘账户失败')
  }

  const handleToggleKillSwitch = () => {
    if (!detail) return
    const nextActive = !detail.account.kill_switch_active
    void runBusy(async () => {
      const updated = await QUANT_API.setKillSwitch(detail.account.account_id, nextActive)
      setDetail((prev) => (prev ? { ...prev, account: updated } : prev))
      setAccounts((prev) =>
        prev.map((a) => (a.account_id === updated.account_id ? updated : a))
      )
    }, "更新紧急停止开关失败")
  }

  const handleRebalance = (e: React.FormEvent) => {
    e.preventDefault()
    if (!detail) return
    const rebalanceKey = rebalanceId.trim()
    if (!rebalanceKey) {
      setError('请填写本次调仓的编号。')
      return
    }
    if (!selectedStrategies.length) {
      setError('请至少选择一个策略来调仓。')
      return
    }
    const buffer = readSelectionBuffer(selectionBuffer)
    if (typeof buffer === 'string') {
      setError(buffer)
      return
    }
    const accountId = detail.account.account_id
    void runBusy(async () => {
      const report = await QUANT_API.rebalanceAccount(accountId, {
        rebalance_id: rebalanceKey,
        universe,
        strategies: selectedStrategies,
        allocation_method: allocationMethod,
        regime_tilts: true,
        target_vol: 0.12,
        fit_target_to_capital: fitTargetToCapital,
        selection_buffer: buffer,
      })
      setLastReport(report)
      await loadDetail(accountId)
    }, '调仓执行失败')
  }

  // A mandate saved or removed from the automation card is mirrored at once, from the
  // server's own response, so the panel does not wait on a reload to show it.
  const applyMandate = useCallback(
    (mandate: PaperMandate | null) => setDetail((prev) => (prev ? { ...prev, mandate } : prev)),
    []
  )

  const activeAccount = detail?.account ?? null
  const currency = activeAccount
    ? (MARKET_CURRENCY[activeAccount.market] ?? activeAccount.market.toUpperCase())
    : ''
  const navRows = (detail?.nav_history ?? []).slice(-NAV_TABLE_ROWS).reverse()
  const fillRows = (detail?.fills ?? []).slice(0, FILLS_TABLE_ROWS)
  const actionRows = (detail?.corporate_actions ?? []).slice(0, ACTIONS_TABLE_ROWS)
  const perfRefreshKey = detail
    ? `${detail.nav_history.length}:${detail.fills.length}:${detail.corporate_actions?.length ?? 0}:${detail.account.equity}`
    : ''
  const targetChips = Object.entries(lastReport?.target_weights ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, TARGET_WEIGHT_CHIPS)

  const createForm = (
          <form onSubmit={handleCreateAccount} className="space-y-3 border-t border-border pt-4">
            <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              新建模拟盘账户
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1.5">
                <Label htmlFor="oms-new-id">账户编号</Label>
                <Input
                  id="oms-new-id"
                  placeholder="如 desk-us-1"
                  autoComplete="off"
                  value={newAcctId}
                  onChange={(e) => setNewAcctId(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="oms-new-market">市场</Label>
                <NativeSelect
                  id="oms-new-market"
                  value={newAcctMarket}
                  onChange={(e) =>
                    setNewAcctMarket(e.target.value as (typeof ACCOUNT_MARKETS)[number]['value'])
                  }
                >
                  {ACCOUNT_MARKETS.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </NativeSelect>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="oms-new-name">账户名称</Label>
              <Input
                id="oms-new-name"
                placeholder="给这个账户起个名字"
                autoComplete="off"
                value={newAcctName}
                onChange={(e) => setNewAcctName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="oms-new-cash">初始资金</Label>
              <Input
                id="oms-new-cash"
                aria-describedby="oms-new-cash-hint"
                type="number"
                min={10000}
                step={10000}
                value={newAcctCash}
                onChange={(e) => setNewAcctCash(e.target.value)}
              />
              <p id="oms-new-cash-hint" className="text-xs text-muted-foreground">
                {groupDigits(newAcctCash) ? `即 ${groupDigits(newAcctCash)} · ` : ''}以所选市场的货币计，至少 10,000。
              </p>
            </div>
            {/* The form's one action reads as the primary one, as the other forms' start buttons do. */}
            <Button type="submit" className="w-full" disabled={busy}>
              新建账户
            </Button>
          </form>
  )

  // A workspace with no account yet is a first visit: the page says what the
  // account is for and puts the form where the reader is looking.
  const firstRun = !loadingAccounts && accounts.length === 0

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* The account card ends where its content does; stretched, it drew an empty panel
            beside the long column of the selected account. */}
        <Card className="self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Shield className="h-4 w-4 text-primary" />
              模拟盘账户
            </CardTitle>
            <CardDescription>
              每个账户是一套留存下来的订单与成交记录，下单前过一遍风控检查，同一编号的调仓不会重复下单。只做模拟成交，不会发出真实委托。
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="text-sm font-medium leading-none">
                已有账户({accounts.length})
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  refreshAccounts(selectedId).catch((err: unknown) =>
                    setError(describeError(err, '加载模拟盘账户失败'))
                  )
                }
                disabled={loadingAccounts || busy}
              >
                <RotateCcw className="h-3.5 w-3.5 mr-1" />
                刷新
              </Button>
            </div>
            <div className="space-y-2">
              {accounts.map((a) => (
                <button
                  key={a.account_id}
                  type="button"
                  onClick={() => handleSelectAccount(a.account_id)}
                  aria-pressed={a.account_id === selectedId}
                  // A write in flight reloads the desk that was selected when it
                  // started, so the selection is held until it settles.
                  disabled={busy}
                  className={`w-full text-left rounded-lg border p-3 transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                    a.account_id === selectedId
                      ? 'border-primary bg-primary/5'
                      : 'border-border hover:bg-muted/50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-sm text-foreground">{a.name}</span>
                    {/* phrasing content only: a block-level Badge would be invalid inside a button */}
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                        a.kill_switch_active
                          ? 'border-transparent bg-destructive text-destructive-foreground'
                          : 'border-transparent bg-secondary text-secondary-foreground'
                      }`}
                    >
                      {marketZh(a.market)}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between gap-2 text-xs text-muted-foreground font-mono">
                    <span className="min-w-0 break-all">{a.account_id}</span>
                    <span className="shrink-0">NAV {fmtMoney(a.equity)}</span>
                  </div>
                </button>
              ))}
              {firstRun && (
                <p className="text-xs text-muted-foreground">还没有模拟盘账户，在右侧新建一个。</p>
              )}
            </div>

            {!firstRun && createForm}
          </CardContent>
        </Card>

        <div className="lg:col-span-2 space-y-6">
          {error && (
            <div role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              {error}
            </div>
          )}

          {firstRun && (
            <Card data-testid="paper-first-run">
              <CardHeader>
                <CardTitle className="text-base">先建一个模拟盘账户</CardTitle>
                <CardDescription>
                  账户从初始资金起步，按策略给出的目标持仓记账。建好之后：
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <ol className="list-decimal space-y-1.5 pl-5 text-sm text-muted-foreground">
                  <li>在「每日自动运行」里设一份交易委托，或者手动调仓一次。</li>
                  <li>每个交易日按最新收盘价估值，更新净值与绩效。</li>
                  <li>在「持仓差异」里看目标仓位和实际持仓差在哪里。</li>
                </ol>
                <Link href="/demo/strategy?from=paper" className="text-sm text-primary underline">先看合成策略跟跑示例</Link>
                {createForm}
              </CardContent>
            </Card>
          )}

          {activeAccount && detail && (
            <>
              <BindingOriginCard key={activeAccount.account_id} accountId={activeAccount.account_id} />
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <CardTitle className="text-base">{activeAccount.name}</CardTitle>
                      <CardDescription className="break-words">
                        账户编号：{activeAccount.account_id} · 市场：{' '}
                        {marketZh(activeAccount.market)}
                      </CardDescription>
                    </div>
                    <Button
                      type="button"
                      variant={activeAccount.kill_switch_active ? 'default' : 'destructive'}
                      size="sm"
                      disabled={busy}
                      onClick={handleToggleKillSwitch}
                    >
                      <AlertTriangle className="h-4 w-4 mr-1.5" />
                      {activeAccount.kill_switch_active ? '解除熔断' : '启动熔断'}
                    </Button>
                  </div>
                  {activeAccount.kill_switch_active && (
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="destructive">熔断中</Badge>
                      <span className="text-xs text-muted-foreground">
                        The pre-trade gate blocks buys; risk-reducing sells remain permitted.
                      </span>
                    </div>
                  )}
                </CardHeader>
                <CardContent className="space-y-5">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    {[
                      { label: `总权益(${currency})`, value: fmtMoney(activeAccount.equity) },
                      { label: `可用现金(${currency})`, value: fmtMoney(activeAccount.cash) },
                      { label: `权益高点(${currency})`, value: fmtMoney(activeAccount.peak_equity) },
                      { label: '回撤', value: fmtPct(activeAccount.drawdown, 2) },
                    ].map((stat) => (
                      <div key={stat.label} className="rounded-md border border-border p-3">
                        <div className="text-xs text-muted-foreground">{stat.label}</div>
                        <div className="mt-1 text-base font-bold font-mono text-foreground">{stat.value}</div>
                      </div>
                    ))}
                  </div>

                  <form onSubmit={handleRebalance} className="rounded-lg border border-border p-4 space-y-3">
                    <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      按信号调仓
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <div className="space-y-1">
                        <Label htmlFor="oms-rebid">调仓编号</Label>
                        <Input
                          id="oms-rebid"
                          value={rebalanceId}
                          onChange={(e) => setRebalanceId(e.target.value)}
                        />
                      </div>
                      <UniverseSelect
                        id="oms-univ"
                        label="信号股票池"
                        value={universe}
                        onValue={setUniverse}
                        catalog={catalog}
                        dense
                      />
                      <div className="space-y-1">
                        <Label htmlFor="oms-alloc">资金分配方式</Label>
                        <select
                          id="oms-alloc"
                          value={allocationMethod}
                          onChange={(e) => setAllocationMethod(e.target.value)}
                          className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                        >
                          {allocationMethods.map((m) => (
                            <option key={m} value={m}>
                              {allocationMethodZh(m)}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <div className="text-xs font-medium text-muted-foreground">
                        策略组合({selectedStrategies.length} 个启用)
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {catalog.strategies.map((s) => {
                          const active = selectedStrategies.includes(s.id)
                          return (
                            <button
                              key={s.id}
                              type="button"
                              onClick={() => toggleStrategy(s.id)}
                              title={s.description_zh ?? s.description}
                              aria-pressed={active}
                              className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                                active
                                  ? 'bg-primary text-primary-foreground border-primary'
                                  : 'bg-background text-muted-foreground border-border hover:bg-muted'
                              }`}
                            >
                              {s.name_zh ?? s.name}
                            </button>
                          )
                        })}
                      </div>
                      {/* The description each button states on hover is written here too, for a phone. */}
                      <ChosenDescriptions
                        label="已选策略的说明"
                        items={catalog.strategies
                          .filter((s) => selectedStrategies.includes(s.id))
                          .map((s) => ({ key: s.id, name: s.name_zh ?? s.name, description: s.description_zh ?? s.description }))}
                      />
                    </div>
                    <div className="space-y-1.5">
                      {/* Named apart from the mandate editor's buffer on the same page: this one is
                        for the single rebalance the button runs. */}
                      <Label htmlFor="oms-selection-buffer">调仓选股缓冲</Label>
                      <Input
                        id="oms-selection-buffer"
                        type="number"
                        min={SELECTION_BUFFER_BOUNDS.min}
                        max={SELECTION_BUFFER_BOUNDS.max}
                        step={SELECTION_BUFFER_BOUNDS.step}
                        value={selectionBuffer}
                        onChange={(e) => setSelectionBuffer(e.target.value)}
                      />
                      <p className="text-xs text-muted-foreground">填小数，0.1 即 10%。</p>
                    </div>
                    <FitTargetCheckbox
                      id="oms-fit"
                      checked={fitTargetToCapital}
                      onChecked={setFitTargetToCapital}
                    />
                    <Button type="submit" disabled={busy}>
                      {busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Play className="mr-2 h-4 w-4" />}
                      按最新信号调仓
                    </Button>
                  </form>

                  {lastReport && (
                    <div role="status" className="rounded-lg border border-border bg-muted/30 p-3 space-y-2 text-xs">
                      <div className="font-semibold text-foreground">
                        Rebalance {lastReport.rebalance_id}: {lastReport.fills.length} filled,{' '}
                        {lastReport.rejected.length} blocked by the pre-trade risk gate
                      </div>
                      {lastReport.signal_meta &&
                        typeof lastReport.signal_meta.inactive_sleeves === 'object' &&
                        lastReport.signal_meta.inactive_sleeves !== null &&
                        Object.keys(lastReport.signal_meta.inactive_sleeves as Record<string, string>).length > 0 && (
                          <div className="text-muted-foreground">
                            {[
                              '没出目标的策略(空仓等待):',
                              ...Object.entries(
                                lastReport.signal_meta.inactive_sleeves as Record<string, string>
                              ).map(([sleeve, reason]) => `${nameOf(sleeve)}(${inactiveReasonZh(reason)})`),
                            ].join(' ')}
                          </div>
                        )}
                      {targetChips.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {targetChips.map(([sym, wt]) => (
                            <Badge key={sym} variant="secondary" className="font-mono">
                              {sym} {(wt * 100).toFixed(1)}%
                            </Badge>
                          ))}
                        </div>
                      )}
                      {lastReport.rejected.map((rej) => (
                        <div key={rej.client_order_id} className="text-destructive font-mono">
                          BLOCKED {rej.side.toUpperCase()} {rej.shares} {rej.symbol}:{' '}
                          {rej.violations.join('; ')}
                        </div>
                      ))}
                    </div>
                  )}
                  <PaperCapitalFitNote capitalFit={lastReport?.capital_fit} />
                  <PaperLotFitNote lotFit={lastReport?.lot_fit} />
                  <PaperMinimumTradeNote lotFit={lastReport?.lot_fit} />
                  <PaperBlockedOrdersNote blockedOrders={lastReport?.blocked_orders} />
                  <IndexMembershipNote
                    membership={membershipInSignalMeta(lastReport?.signal_meta)}
                  />
                  <ProviderBackoffNote backoff={backoffInSignalMeta(lastReport?.signal_meta)} />
                </CardContent>
              </Card>
              
              {/* Keyed per account: switching desks resets the automation state with it. */}
              <div ref={sectionsRef} className="space-y-6">
              <SectionJumps scopeRef={sectionsRef} />
              <div data-section-title="每日自动运行">
              {/* Keyed per account: switching desks resets the automation state with it. */}
              <PaperAutomationCard
                key={activeAccount.account_id}
                catalog={catalog}
                detail={detail}
                busy={busy}
                onBusy={runBusy}
                onChanged={() => refreshAccounts(selectedId)}
                onMandateSaved={applyMandate}
              />
              </div>
              <div data-section-title="运行追溯">

              <RunTrace key={`trace-${activeAccount.account_id}`} accountId={activeAccount.account_id} />
              </div>
              <div data-section-title="持仓差异">
              <DeviationsView key={`deviation-${activeAccount.account_id}`} accountId={activeAccount.account_id} />
              </div>

              <div data-section-title="实盘表现">
              <PaperPerformanceCard
                key={`perf-${activeAccount.account_id}`}
                accountId={activeAccount.account_id}
                currency={currency}
                refreshKey={perfRefreshKey}
              />
              </div>

              <Card data-section-title="持仓与成交">
                <CardHeader>
                  <CardTitle className="text-base">当前持仓与成交记录</CardTitle>
                </CardHeader>
                <CardContent className="space-y-6">
                  <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                    <table className="w-full text-xs">
                      <thead className="bg-muted/50">
                        <tr>
                          <th scope="col" className="px-3 py-2 text-left font-medium">代码</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">股数</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">T+1 锁定</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">成本价</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">最新价</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">市值</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">浮动盈亏</th>
                          <th scope="col" className="px-2.5 py-2 font-medium">研究</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeAccount.positions.map((pos) => (
                          <tr key={pos.symbol} className="border-t border-border">
                            <td className="px-3 py-2 font-medium font-mono">{pos.symbol}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{pos.shares}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{pos.bought_today}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{pos.avg_cost.toFixed(2)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{pos.last_price.toFixed(2)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{fmtMoney(pos.market_value)}</td>
                            <td className={`px-2.5 py-2 text-right font-mono ${pnlClass(pos.unrealized_pnl)}`}>
                              {pos.unrealized_pnl >= 0 ? '+' : ''}
                              {fmtMoney(pos.unrealized_pnl)}
                            </td>
                            <td className="px-2.5 py-2 whitespace-nowrap" aria-label={`研究 ${pos.symbol}`}>
                              <ResearchLinks symbol={pos.symbol} />
                            </td>
                          </tr>
                        ))}
                        {activeAccount.positions.length === 0 && (
                          <tr>
                            <td colSpan={7} className="px-3 py-4 text-center text-muted-foreground">
                              100% cash — no open positions.
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </ScrollRegion>

                  {navRows.length >= 2 && (
                    <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                      <table className="w-full text-xs">
                        <thead className="bg-muted/50">
                          <tr>
                            <th scope="col" className="px-3 py-2 text-left font-medium">截至</th>
                            <th scope="col" className="px-2.5 py-2 text-right font-medium">权益</th>
                            <th scope="col" className="px-2.5 py-2 text-right font-medium">现金</th>
                            <th scope="col" className="px-2.5 py-2 text-right font-medium">市值</th>
                            <th scope="col" className="px-2.5 py-2 text-right font-medium">回撤</th>
                            <th scope="col" className="px-2.5 py-2 text-right font-medium">当日收益</th>
                            <th scope="col" className="px-2.5 py-2 text-right font-medium">持仓数</th>
                          </tr>
                        </thead>
                        <tbody>
                          {navRows.map((snap) => (
                            <tr key={snap.as_of} className="border-t border-border">
                              <td className="px-3 py-2 font-mono">{snap.as_of}</td>
                              <td className="px-2.5 py-2 text-right font-mono">{fmtMoney(snap.equity)}</td>
                              <td className="px-2.5 py-2 text-right font-mono">{fmtMoney(snap.cash)}</td>
                              <td className="px-2.5 py-2 text-right font-mono">{fmtMoney(snap.market_value)}</td>
                              <td className="px-2.5 py-2 text-right font-mono">{fmtPct(snap.drawdown, 2)}</td>
                              <td className={`px-2.5 py-2 text-right font-mono ${pnlClass(snap.daily_return ?? 0)}`}>
                                {fmtPct(snap.daily_return, 2)}
                              </td>
                              <td className="px-2.5 py-2 text-right font-mono">{snap.positions_count}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </ScrollRegion>
                  )}

                  {fillRows.length > 0 && (
                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        最近成交(显示 {fillRows.length} / {detail.fills.length} 笔)
                      </h4>
                      <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                        <table className="w-full text-xs">
                          <thead className="bg-muted/50">
                            <tr>
                              <th scope="col" className="px-3 py-2 text-left font-medium">调仓</th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">代码</th>
                              <th scope="col" className="px-2.5 py-2 text-left font-medium">方向</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">股数</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">成交价</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">摩擦</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">已实现盈亏</th>
                            </tr>
                          </thead>
                          <tbody>
                            {fillRows.map((f) => (
                              <tr key={f.client_order_id} className="border-t border-border">
                                <td className="px-3 py-2 font-mono text-muted-foreground">
                                  {f.rebalance_id ?? '—'}
                                </td>
                                <td className="px-3 py-2 font-medium font-mono">{f.symbol}</td>
                                <td className="px-2.5 py-2">{recommendationZh(f.side)}</td>
                                <td className="px-2.5 py-2 text-right font-mono">{f.shares}</td>
                                <td className="px-2.5 py-2 text-right font-mono">{f.fill_price.toFixed(2)}</td>
                                <td className="px-2.5 py-2 text-right font-mono">
                                  {(f.commission_and_tax + f.slippage_cost + f.impact_cost).toFixed(2)}
                                </td>
                                <td className={`px-2.5 py-2 text-right font-mono ${pnlClass(f.realized_pnl)}`}>
                                  {f.realized_pnl >= 0 ? '+' : ''}
                                  {fmtMoney(f.realized_pnl)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </ScrollRegion>
                    </div>
                  )}

                  {actionRows.length > 0 && (
                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        公司行为(显示 {actionRows.length} / {detail.corporate_actions?.length ?? actionRows.length} 笔)
                      </h4>
                      <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                        <table className="w-full text-xs">
                          <thead className="bg-muted/50">
                            <tr>
                              <th scope="col" className="px-3 py-2 text-left font-medium">除权日</th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">代码</th>
                              <th scope="col" className="px-2.5 py-2 text-left font-medium">类型</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">条款</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">股数变化</th>
                              <th scope="col" className="px-2.5 py-2 text-right font-medium">现金变化</th>
                              <th scope="col" className="px-2.5 py-2 text-left font-medium">来源</th>
                            </tr>
                          </thead>
                          <tbody>
                            {actionRows.map((a) => (
                              <tr key={a.action_id} className="border-t border-border">
                                <td className="px-3 py-2 font-mono text-muted-foreground">{a.ex_date}</td>
                                <td className="px-3 py-2 font-medium font-mono">{a.symbol}</td>
                                <td className="px-2.5 py-2 uppercase font-mono">
                                  <Badge variant={a.action_type === 'split' ? 'secondary' : 'outline'}>
                                    {a.action_type === 'split' ? '拆股' : '分红'}
                                  </Badge>
                                </td>
                                <td className="px-2.5 py-2 text-right font-mono">
                                  {a.action_type === 'split' ? `${a.value}x` : `${a.value.toFixed(4)}/sh`}
                                </td>
                                <td className="px-2.5 py-2 text-right font-mono">
                                  {a.share_delta >= 0 ? `+${a.share_delta}` : a.share_delta}
                                </td>
                                <td className="px-2.5 py-2 text-right font-mono">
                                  {a.cash_delta > 0 ? `+${fmtMoney(a.cash_delta)}` : '0.00'}
                                </td>
                                <td className="px-2.5 py-2 font-mono text-muted-foreground">{a.source}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </ScrollRegion>
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
