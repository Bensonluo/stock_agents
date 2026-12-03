// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { QUANT_API } from './quant-api'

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
})
