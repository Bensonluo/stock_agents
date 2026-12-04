// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { QUANT_API, weightFreeAllocationMethods, type PaperMandateRequest } from './quant-api'

describe('QUANT_API client', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('fetches catalog from /api/quant/catalog', async () => {
    const payload = {
      factors: [{ name: 'momentum_6_1', family: 'momentum', min_bars: 126, description: 'Mom' }],
      strategies: [{ id: 'defensive', name: 'Defensive', family: 'defensive', description: 'Def' }],
      allocation_methods: ['risk_parity', 'hrp'],
      universes: {},
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(payload), { status: 200 })
    )

    const result = await QUANT_API.getCatalog()
    expect(result.factors).toHaveLength(1)
    // GET requests carry no init: assert on the URL argument, not the whole call shape.
    expect(fetchSpy.mock.calls[0]?.[0]).toContain('/api/quant/catalog')
    expect(fetchSpy.mock.calls[0]?.[1]).toBeUndefined()
  })

  it('propagates FastAPI detail message on non-2xx backtest response', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Unknown strategy' }), {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      })
    )

    await expect(
      QUANT_API.runBacktest({
        universe: 'us_core_leaders',
        strategies: ['bad_strategy'],
      })
    ).rejects.toThrow('Unknown strategy')
  })

  it('sends POST payload for OMS kill switch toggle', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          account_id: 'desk-1',
          name: 'Desk 1',
          market: 'us',
          initial_cash: 100000,
          cash: 100000,
          equity: 100000,
          peak_equity: 100000,
          drawdown: 0,
          kill_switch_active: true,
          positions: [],
        }),
        { status: 200 }
      )
    )

    const acct = await QUANT_API.setKillSwitch('desk-1', true)
    expect(acct.kill_switch_active).toBe(true)
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining('/api/quant/oms/accounts/desk-1/kill-switch'),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ active: true }),
      })
    )
  })

  it('offers only allocation methods that need no fixed sleeve weights', () => {
    // "static" sizing needs weights neither the live signal nor a mandate can carry.
    expect(weightFreeAllocationMethods(['equal', 'inv_vol', 'risk_parity', 'hrp', 'static'])).toEqual([
      'equal',
      'inv_vol',
      'risk_parity',
      'hrp',
    ])
    expect(weightFreeAllocationMethods(['static', 'novel_method'])).toEqual([])
  })

  it('saves a trading mandate with PUT and removes it with DELETE', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ account_id: 'desk-1', mandate: { enabled: false } }), {
          status: 200,
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ account_id: 'desk-1', mandate: null, deleted: true }), {
          status: 200,
        })
      )

    // A complete, valid mandate: the wire contract is the whole instruction set.
    const mandateRequest: PaperMandateRequest = {
      enabled: false,
      universe: 'us_core_leaders',
      symbols: [],
      period: '2y',
      strategies: ['cross_sectional'],
      allocation_method: 'risk_parity',
      rebalance_freq: 'monthly',
      regime_tilts: true,
      target_vol: 0.12,
      soft_drawdown: 0.1,
      hard_drawdown: 0.2,
      max_single_weight: 0.25,
      max_sector_weight: 0.4,
      max_drawdown_kill_switch: 0.2,
      turnover_deadband: 0.005,
    }
    const saved = await QUANT_API.setMandate('desk-1', mandateRequest)
    const removed = await QUANT_API.deleteMandate('desk-1')

    expect(saved.mandate.enabled).toBe(false)
    expect(removed.deleted).toBe(true)
    expect(fetchSpy).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('/api/quant/oms/accounts/desk-1/mandate'),
      expect.objectContaining({
        method: 'PUT',
        body: JSON.stringify(mandateRequest),
      })
    )
    expect(fetchSpy).toHaveBeenNthCalledWith(
      2,
      expect.stringContaining('/api/quant/oms/accounts/desk-1/mandate'),
      expect.objectContaining({ method: 'DELETE' })
    )
  })

  it('marks to market from live prices, runs the daily cycle, and reads its status', async () => {
    const navSnapshot = {
      account_id: 'desk-1',
      as_of: '2026-12-02',
      equity: 100000,
      cash: 100000,
      market_value: 0,
      drawdown: 0,
      daily_return: null,
      positions_count: 0,
      turnover: 0,
    }
    const cycleResult = {
      ran_at: '2026-12-03T16:00:00',
      as_of: '2025-01-27',
      accounts: [],
      summary: { total: 0, marked: 0, rebalanced: 0, skipped: 0, failed: 0 },
    }
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ ...navSnapshot, prices: {}, mark_dates: {}, stale_symbols: [] }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(new Response(JSON.stringify(cycleResult), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            scheduler: { enabled: false, time: '16:00', next_run_at: '2026-12-04T16:00:00' },
            last_run_at: null,
            last_result: null,
            running: false,
          }),
          { status: 200 }
        )
      )

    const marked = await QUANT_API.markToMarketLive('desk-1')
    const run = await QUANT_API.runDailyCycle()
    const status = await QUANT_API.getCycleStatus()

    expect(marked.as_of).toBe('2026-12-02')
    expect(run.summary.total).toBe(0)
    expect(status.scheduler.next_run_at).toBe('2026-12-04T16:00:00')
    // A POST with no options sends an empty JSON body; the status read is a bare GET.
    expect(fetchSpy.mock.calls[0]?.[0]).toContain('/api/quant/oms/accounts/desk-1/mark-to-market/live')
    expect(fetchSpy.mock.calls[0]?.[1]).toEqual(expect.objectContaining({ body: '{}' }))
    expect(fetchSpy.mock.calls[1]?.[0]).toContain('/api/quant/oms/daily-cycle')
    expect(fetchSpy.mock.calls[1]?.[1]).toEqual(expect.objectContaining({ method: 'POST', body: '{}' }))
    expect(fetchSpy.mock.calls[2]?.[1]).toBeUndefined()
  })

  it('fetches persisted daily-cycle history with optional filter query params', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ runs: [], count: 0, limit: 20 }), { status: 200 })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ runs: [], count: 0, limit: 5 }), { status: 200 })
      )

    const all = await QUANT_API.getCycleHistory()
    const filtered = await QUANT_API.getCycleHistory({
      limit: 5,
      account_id: 'desk-1',
      trigger_source: 'scheduled',
    })

    expect(all.count).toBe(0)
    expect(filtered.limit).toBe(5)
    expect(fetchSpy.mock.calls[0]?.[0]).toMatch(/\/api\/quant\/oms\/daily-cycle\/history$/)
    expect(fetchSpy.mock.calls[1]?.[0]).toContain(
      '/api/quant/oms/daily-cycle/history?limit=5&account_id=desk-1&trigger_source=scheduled'
    )
  })

  it('fetches paper account performance attribution with optional benchmark and symbol cap', async () => {
    const stub = { account_id: 'desk-1', market: 'us' }
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify(stub), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(stub), { status: 200 }))

    const bare = await QUANT_API.getAccountPerformance('desk-1')
    const custom = await QUANT_API.getAccountPerformance('desk-1', {
      benchmark: '^HSI',
      top_symbols: 10,
    })

    expect(bare.account_id).toBe('desk-1')
    expect(custom.account_id).toBe('desk-1')
    expect(fetchSpy.mock.calls[0]?.[0]).toMatch(/\/api\/quant\/oms\/accounts\/desk-1\/performance$/)
    expect(fetchSpy.mock.calls[1]?.[0]).toContain(
      '/api/quant/oms/accounts/desk-1/performance?benchmark=%5EHSI&top_symbols=10'
    )
  })
})
