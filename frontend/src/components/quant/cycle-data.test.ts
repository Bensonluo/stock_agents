import { describe, expect, it } from 'vitest'
import type { QuantMembershipMeta } from '@/lib/quant-api'
import { MAX_NAMED, cycleDataLines } from './cycle-data'

// The member list of a wide index universe, as a load reports it.
const MEMBERSHIP: QuantMembershipMeta = {
  universe: 'cn_csi300_index',
  index_code: '000300',
  source: 'csindex-cons-file',
  as_of: '2026-11-28',
  point_in_time: false,
  members: 300,
  fetched_at: '2026-12-04T20:07:00+00:00',
  cache_age_hours: 30.5,
  members_stale: false,
  stale_reason: null,
  sector_source: 'shenwan_level1',
  sector_fetched_at: '2026-12-04T20:07:01+00:00',
  sector_coverage: 1.0,
  sector_count: 26,
  sector_collisions: 0,
  industries_answered: 31,
  sectors_stale: false,
  sector_stale_reason: null,
  caveat: 'Latest published index membership, not point-in-time.',
}

// A back-off row as the backend writes it.
function leg(state: 'closed' | 'probing' | 'paused', skipped: number) {
  return {
    state,
    paused_until: state === 'paused' ? '2026-12-05T09:05:00+00:00' : null,
    cooldown_seconds: 300,
    consecutive_failures: state === 'closed' ? 0 : 7,
    escalations: 0,
    skipped,
  }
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

// One day's load of a wide index universe, as the cycle keeps it: 7 of 307 names not
// loaded, two legs the back-off skipped attempts of, filings short of the names asked.
const DAY: Record<string, unknown> = {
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
    'akshare-cn-hist': leg('closed', 12),
    'yfinance-hist': leg('paused', 297),
    // Held when the load ended, with nothing skipped in it.
    'eastmoney-hk-hist': leg('paused', 0),
  },
  membership: MEMBERSHIP,
  fundamentals: FUNDAMENTALS,
}

const STALE: QuantMembershipMeta = {
  ...MEMBERSHIP,
  members_stale: true,
  stale_reason: 'source failed (TimeoutError)',
  sectors_stale: true,
  sector_stale_reason: 'swsresearch.com unreachable',
}

const MEMBER_STALE_LINE =
  '成分股名单未能刷新(source failed (TimeoutError)); 使用的副本已是 30.5 小时前的。'
const SECTORS_STALE_LINE =
  '行业分类未能刷新(swsresearch.com unreachable)。'
const ZERO_FILINGS_LINE =
  "本账户的股票池没有匹配到 A 股财报; 只用基本面的策略保持空仓,不退回价格信号。"

/** The lines for a report whose signal metadata carries `dataMeta` under `data_meta`. */
function lines(dataMeta: unknown) {
  return cycleDataLines({ data_meta: dataMeta })
}

/** A day that left nothing to state: every name loaded, nothing skipped, filings complete. */
const QUIET_DAY = {
  ...DAY,
  loaded_count: 307,
  failed_count: 0,
  failed_examples: [],
  provider_backoff: { 'eastmoney-hk-hist': leg('paused', 0) },
  fundamentals: { ...FUNDAMENTALS, loaded_count: 300, failed_count: 0, failed_examples: [], market_caps_count: 300 },
}

describe('cycleDataLines', () => {
  it('states why no industry classification was available, when the load says', () => {
    const reason = 'only 5 of 31 industries answered (24 raised, 2 came back empty)'
    const withoutSectors: QuantMembershipMeta = {
      ...MEMBERSHIP,
      sector_source: null,
      sector_fetched_at: null,
      sector_coverage: null,
      sector_count: 0,
      industries_answered: null,
      sector_missing_reason: reason,
    }
    expect(lines({ ...DAY, membership: withoutSectors })).toContain(
      `没有可用的行业分类(${reason})。`
    )
  })

  it('states the bars that lie outside their board\'s daily limit, when the load found some', () => {
    const audit = {
      checked_bars: 4800,
      beyond_limit: 7,
      symbols: 5,
      examples: [
        { symbol: '600009', date: '2024-05-06', field: 'close', move_pct: -52.1, limit_pct: 10.0 },
        { symbol: '000002', date: '2024-08-01', field: 'low', move_pct: -33.3, limit_pct: 10.0 },
      ],
      unaudited_first_bars: 5,
      rule: 'a rule',
    }
    const quiet = lines(QUIET_DAY)
    const stated = lines({ ...QUIET_DAY, bar_audit: audit })

    const auditLineText =
      '超出板块涨跌停价的行情:7 根,涉及 5 只 ' +
      // The report names two of the seven; the count covers the rest.
      '(600009 2024-05-06 close -52.1%、000002 2024-08-01 low -33.3% (另有 5 个)); 审计只做陈述,未做修改。'
    // The quiet day's one line is about the member list; the audit's line comes before it.
    expect(stated).toEqual([auditLineText, ...quiet])
    // A clean load, a load without an audit and one whose audit does not read state nothing.
    const unreadable: unknown[] = [{ ...audit, beyond_limit: 0, symbols: 0 }, undefined, 'x']
    for (const block of unreadable) {
      const quiet: Record<string, unknown> = { ...QUIET_DAY }
      delete quiet.bar_audit
      const withBlock = block === undefined ? quiet : { ...quiet, bar_audit: block }
      expect(lines(withBlock)).toEqual(lines(quiet))
    }
  })

  it('adds no line for a classification that is missing without a stated reason', () => {
    const older = { ...MEMBERSHIP, sector_source: null, sector_coverage: null, sector_count: 0 }
    const mistyped = { ...older, sector_missing_reason: 31 } as unknown as QuantMembershipMeta

    for (const membership of [older, mistyped]) {
      const stated = lines({ ...DAY, membership })
      expect(stated).not.toContain('行业分类')
      expect(stated.length).toBe(lines({ ...DAY, membership: MEMBERSHIP }).length)
    }
  })

  it('names at most this many of what was not loaded; the count covers the rest', () => {
    expect(MAX_NAMED).toBe(4)
  })

  it('states the data a day was built on, most important first', () => {
    expect(lines({ ...DAY, membership: STALE })).toEqual([
      '已加载 300 / 307 只股票的历史行情 · 485 根 · 截至 2026-12-04',
      '未加载:688000(All providers failed for 688000)、688001(All providers failed for 688001)、688002(All providers failed for 688002)、688003(All providers failed for 688003) (另有 3 个)',
      '数据源退避:本次加载跳过 309 次 (yfinance-hist 297, akshare-cn-hist 12); 这些股票的历史行情改由后面的数据源提供。',
      'A 股基本面:财报 280 / 300 只 · 市值 290 / 300 只 · 缺失:600280、600281、600282、600283 (另有 16 个)',
      MEMBER_STALE_LINE,
      SECTORS_STALE_LINE,
    ])
  })

  it('reads the allocation metadata beside the data block without reading it as data', () => {
    expect(cycleDataLines({ as_of_bar: '2026-11-30', drawdown_scale: 1.0, data_meta: DAY })).toEqual(
      lines(DAY)
    )
  })

  describe('when there is nothing to state', () => {
    it('says nothing for a day that left nothing out', () => {
      expect(lines({ ...QUIET_DAY, membership: MEMBERSHIP })).toEqual([])
    })

    it('says nothing without a data block', () => {
      for (const signalMeta of [undefined, null, {}, { as_of_bar: '2026-11-30' }, { data_meta: 'none' }]) {
        expect(cycleDataLines(signalMeta as Record<string, unknown> | null | undefined)).toEqual([])
      }
    })
  })

  describe('the names that were not loaded', () => {
    it('counts them against every name asked', () => {
      expect(lines({ loaded_count: 299, failed_count: 1 })).toEqual(['已加载 299 / 300 只股票的历史行情'])
    })

    it('uses the singular for one name and for one bar', () => {
      expect(lines({ loaded_count: 0, failed_count: 1 })).toEqual(['已加载 0 / 1 只股票的历史行情'])
      expect(lines({ loaded_count: 9, failed_count: 1, bars: 1 })).toEqual([
        '已加载 9 / 10 只股票的历史行情 · 1 根',
      ])
    })

    it('names every one, with no count left over, when they are few', () => {
      expect(
        lines({
          loaded_count: 298,
          failed_count: 2,
          failed_examples: [
            { symbol: '688001', reason: 'All providers failed for 688001' },
            { symbol: '688000', reason: 'All providers failed for 688000' },
          ],
        })
      ).toEqual([
        '已加载 298 / 300 只股票的历史行情',
        '未加载:688001(All providers failed for 688001)、688000(All providers failed for 688000)',
      ])
    })

    it('states the bars and the last bar only where the load reported them', () => {
      expect(lines({ loaded_count: 300, failed_count: 7, bars: 485 })).toEqual([
        '已加载 300 / 307 只股票的历史行情 · 485 根',
      ])
      expect(lines({ loaded_count: 300, failed_count: 7, end: '2026-12-04' })).toEqual([
        '已加载 300 / 307 只股票的历史行情 · 截至 2026-12-04',
      ])
    })

    it('leaves out a count or an example that does not read', () => {
      expect(lines({ loaded_count: '300', failed_count: 7 })).toEqual([])
      expect(lines({ loaded_count: 300, failed_count: -1 })).toEqual([])
      // No examples: the count stands alone, and none are invented for it.
      expect(lines({ loaded_count: 300, failed_count: 7, failed_examples: '688000' })).toEqual([
        '已加载 300 / 307 只股票的历史行情',
      ])
      expect(
        lines({
          loaded_count: 300,
          failed_count: 3,
          failed_examples: [
            { symbol: '688000', reason: 'All providers failed for 688000' },
            { symbol: 688001, reason: 'empty frame' },
            { symbol: '688002' },
          ],
        })
      ).toEqual([
        '已加载 300 / 303 只股票的历史行情',
        '未加载:688000(All providers failed for 688000) (另有 2 个)',
      ])
    })
  })

  describe('the provider back-off', () => {
    it('counts a leg only for the attempts this load skipped', () => {
      expect(lines({ provider_backoff: DAY.provider_backoff })).toEqual([
        '数据源退避:本次加载跳过 309 次 (yfinance-hist 297, akshare-cn-hist 12); 这些股票的历史行情改由后面的数据源提供。',
      ])
    })

    it('says nothing while no attempt was skipped', () => {
      expect(lines({ provider_backoff: { 'eastmoney-hk-hist': leg('paused', 0) } })).toEqual([])
      expect(lines({ provider_backoff: null })).toEqual([])
    })

    it('uses the singular for one attempt', () => {
      expect(lines({ provider_backoff: { 'akshare-cn-hist': leg('closed', 1) } })).toEqual([
        '数据源退避:本次加载跳过 1 次 (akshare-cn-hist 1); 这些股票的历史行情改由后面的数据源提供。',
      ])
    })

    it('names four legs and counts the rest', () => {
      const names = ['a-hist', 'b-hist', 'c-hist', 'd-hist', 'e-hist', 'f-hist']
      const backoff = Object.fromEntries(names.map((name) => [name, leg('closed', 2)]))

      expect(lines({ provider_backoff: backoff })).toEqual([
        '数据源退避:本次加载跳过 12 次 (a-hist 2, b-hist 2, c-hist 2, d-hist 2;另有 2 条); 这些股票的历史行情改由后面的数据源提供。',
      ])
    })
  })

  describe('unpriced tail bars', () => {
    it('states the bars left out after the price-limit line', () => {
      expect(
        lines({ unpriced_tail_bars: { names: 300, bars: 301, last: '2026-12-18' } })
      ).toEqual([
        '未定价行情:301 根 / 300 只,最晚到 2026-12-18,已被留下; 行情截至最后一根有价格的 bar。',
      ])
    })

    it('says nothing while the load states none', () => {
      expect(lines({ unpriced_tail_bars: null })).toEqual([])
      expect(lines({ unpriced_tail_bars: { names: 2, bars: 1, last: '2026-12-18' } })).toEqual([])
    })
  })

  describe('the CN fundamentals', () => {
    it('counts the filings and the market caps against every name asked', () => {
      expect(lines({ fundamentals: DAY.fundamentals })).toEqual([
        'A 股基本面:财报 280 / 300 只 · 市值 290 / 300 只 · 缺失:600280、600281、600282、600283 (另有 16 个)',
      ])
    })

    it('states market caps that are short although every name has its filings', () => {
      expect(
        lines({
          fundamentals: { loaded_count: 300, failed_count: 0, market_caps_count: 290 },
        })
      ).toEqual(['A 股基本面:财报 300 / 300 只 · 市值 290 / 300 只'])
    })

    it('names four and counts the rest', () => {
      const without = ['600296', '600297', '600298', '600299', '600295']

      expect(lines({ fundamentals: { ...FUNDAMENTALS, failed_examples: without } })).toEqual([
        'A 股基本面:财报 280 / 300 只 · 市值 290 / 300 只 · 缺失:600296、600297、600298、600299 (另有 16 个)',
      ])
    })

    it("states a day without one filing in the banner's words, and no counts", () => {
      expect(
        lines({ fundamentals: { ...FUNDAMENTALS, loaded_count: 0, failed_count: 300, failed_examples: [] } })
      ).toEqual([ZERO_FILINGS_LINE])
    })

    it('says nothing while nothing is asked for or nothing is short', () => {
      expect(lines({})).toEqual([])
      expect(lines({ fundamentals: QUIET_DAY.fundamentals })).toEqual([])
      // Half-read counts are left out rather than shown.
      expect(lines({ fundamentals: { loaded_count: 280 } })).toEqual([])
      expect(lines({ fundamentals: { loaded_count: 280, failed_count: '20' } })).toEqual([])
    })
  })

  describe('a member or industry list that could not be refreshed', () => {
    it('says nothing while both are current', () => {
      expect(lines({ membership: MEMBERSHIP })).toEqual([])
    })

    it('states each stale list with its own reason', () => {
      expect(lines({ membership: { ...STALE, sectors_stale: false } })).toEqual([MEMBER_STALE_LINE])
      expect(lines({ membership: { ...STALE, members_stale: false } })).toEqual([SECTORS_STALE_LINE])
    })

    it('says nothing for a membership block that does not read whole', () => {
      expect(lines({ membership: { ...STALE, caveat: undefined } })).toEqual([])
    })
  })
})
