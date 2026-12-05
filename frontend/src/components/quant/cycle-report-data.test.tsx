// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { PaperCycleAccountReport, PaperCycleResult, QuantMembershipMeta } from '@/lib/quant-api'
import { CycleReport } from './CycleReport'
import { IndexMembershipNote } from './IndexMembershipNote'

// A wide index universe whose member list and industry classification could not be
// refreshed, as the cycle keeps it in a report's signal metadata.
const STALE_MEMBERSHIP: QuantMembershipMeta = {
  universe: 'cn_csi300_index',
  index_code: '000300',
  source: 'csindex-cons-file',
  as_of: '2026-11-28',
  point_in_time: false,
  members: 300,
  fetched_at: '2026-12-04T20:07:00+00:00',
  cache_age_hours: 30.5,
  members_stale: true,
  stale_reason: 'source failed (TimeoutError)',
  sector_source: 'shenwan_level1',
  sector_fetched_at: '2026-12-04T20:07:01+00:00',
  sector_coverage: 1.0,
  sector_count: 26,
  sector_collisions: 0,
  industries_answered: 31,
  sectors_stale: true,
  sector_stale_reason: 'swsresearch.com unreachable',
  caveat: 'Latest published index membership, not point-in-time.',
}

// The CN fundamentals of that day: filings short of the names asked.
const FUNDAMENTALS: Record<string, unknown> = {
  pit_lag_days: 1,
  loaded_count: 280,
  failed_count: 20,
  failed_examples: ['600280', '600281', '600282', '600283', '600284'],
  market_caps_count: 290,
  restated_records_count: 4,
  restatement_caveat: 'Later filings may restate.',
}

// What the cycle kept of one day's load: 7 of 307 names not loaded, two legs the
// back-off skipped attempts of, filings short of the names asked.
const DATA_META: Record<string, unknown> = {
  universe: 'cn_csi300_index',
  market: 'cn',
  period: '2y',
  bars: 485,
  start: '2024-12-05',
  end: '2026-12-04',
  data_sha256: 'a'.repeat(64),
  loaded_count: 300,
  failed_count: 7,
  failed_examples: [0, 1, 2, 3, 4].map((n) => ({
    symbol: `68800${n}`,
    reason: `All providers failed for 68800${n}`,
  })),
  provider_backoff: {
    'akshare-cn-hist': {
      state: 'closed',
      paused_until: null,
      cooldown_seconds: 300,
      consecutive_failures: 0,
      escalations: 0,
      skipped: 12,
    },
    'yfinance-hist': {
      state: 'paused',
      paused_until: '2026-12-05T09:05:00+00:00',
      cooldown_seconds: 300,
      consecutive_failures: 7,
      escalations: 0,
      skipped: 297,
    },
  },
  membership: STALE_MEMBERSHIP,
  fundamentals: FUNDAMENTALS,
}

// A day that left nothing to state: every name loaded, nothing skipped, filings complete.
const QUIET_DAY: Record<string, unknown> = {
  ...DATA_META,
  loaded_count: 307,
  failed_count: 0,
  failed_examples: [],
  provider_backoff: {},
  membership: { ...STALE_MEMBERSHIP, members_stale: false, sectors_stale: false },
  fundamentals: { ...FUNDAMENTALS, loaded_count: 307, failed_count: 0, failed_examples: [], market_caps_count: 307 },
}

const DATA_LINES = [
  'History loaded for 300 of 307 names · 485 bars to 2026-12-04',
  'Not loaded: 688000 (All providers failed for 688000), 688001 (All providers failed for 688001), ' +
    '688002 (All providers failed for 688002), 688003 (All providers failed for 688003) (+3 more)',
  'Provider back-off: 309 attempts skipped in this load (yfinance-hist 297, akshare-cn-hist 12); ' +
    'for those symbols the history chain went on to its later legs.',
  'CN fundamentals: filings for 280 of 300 names · market caps for 290 of 300 names · none for: ' +
    '600280, 600281, 600282, 600283 (+16 more)',
  'The member list could not be refreshed (source failed (TimeoutError)); the copy used is 30.5 hours old.',
  'The industry classification could not be refreshed (swsresearch.com unreachable).',
]

function cycleResult(
  signalMeta: PaperCycleAccountReport['signal_meta'],
  overrides: Partial<PaperCycleAccountReport> = {}
): PaperCycleResult {
  return {
    ran_at: '2026-12-05T16:00:00.123456',
    as_of: '2026-12-04',
    accounts: [
      {
        account_id: 'cn-paper',
        status: 'marked',
        as_of: '2026-12-04',
        reason: null,
        error: null,
        nav: null,
        rebalance_due: false,
        rebalance_id: null,
        rebalance_trigger: null,
        fills: 0,
        rejected: 0,
        rejected_orders: [],
        blocked_symbols: [],
        drawdown: 0,
        drawdown_breach: false,
        missing_symbols: [],
        stale_symbols: [],
        signal_meta: signalMeta,
        ...overrides,
      },
    ],
    summary: { total: 1, marked: 1, rebalanced: 0, skipped: 0, failed: 0 },
  }
}

/** The notes of the one account row, in the order they read. */
function rowNotes(): string[] {
  return screen.getAllByRole('listitem').map((item) => item.textContent ?? '')
}

afterEach(cleanup)

describe('CycleReport', () => {
  it('states in the account row the data the day was built on, after what the account did', () => {
    render(
      <CycleReport
        result={cycleResult(
          { as_of_bar: '2026-12-04', data_meta: DATA_META },
          { status: 'rebalanced', rebalance_due: true, fills: 13 }
        )}
      />
    )

    expect(rowNotes()).toEqual([
      'as of 2026-12-04',
      '13 filled, 0 blocked by the pre-trade risk gate',
      ...DATA_LINES,
    ])
  })

  it('states them on a day that only marks the account', () => {
    render(<CycleReport result={cycleResult({ data_meta: DATA_META })} />)

    expect(rowNotes()).toEqual(['as of 2026-12-04', ...DATA_LINES])
  })

  it('reads as it did for a row that carries no data facts, or none to state', () => {
    for (const signalMeta of [
      {},
      { as_of_bar: '2026-11-30', drawdown_scale: 1.0 },
      { data_meta: QUIET_DAY },
    ]) {
      const { unmount } = render(<CycleReport result={cycleResult(signalMeta)} />)
      expect(rowNotes()).toEqual(['as of 2026-12-04'])
      unmount()
    }
  })

  it('says of a stale list what the membership note says', () => {
    const { unmount } = render(<IndexMembershipNote membership={STALE_MEMBERSHIP} />)
    const note = screen.getByRole('note', { name: 'Index membership' }).textContent ?? ''
    unmount()

    render(<CycleReport result={cycleResult({ data_meta: DATA_META })} />)
    const stale = DATA_LINES.slice(-2)
    for (const line of stale) {
      expect(rowNotes()).toContain(line)
      expect(note).toContain(line)
    }
  })
})
