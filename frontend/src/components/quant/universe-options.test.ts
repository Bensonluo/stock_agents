import { describe, expect, it } from 'vitest'
import type { QuantCatalog, QuantIndexUniverseSpec } from '@/lib/quant-api'
import { mandateUniverseOptions } from './automation-format'
import {
  indexUniverse,
  membershipInSignalMeta,
  universeGroups,
  universeOptions,
} from './universe-options'

const CSI300: QuantIndexUniverseSpec = {
  id: 'cn_csi300_index',
  name: 'China A-Share CSI 300 Index Members',
  market: 'cn',
  description: 'The published members of the CSI 300.',
  benchmark: '000001.SS',
  index_code: '000300',
  point_in_time: false,
  caveat: 'Latest published index membership, not point-in-time.',
}

const catalog: QuantCatalog = {
  factors: [],
  strategies: [],
  allocation_methods: [],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT'],
      sectors: {},
    },
    cn_leaders: {
      id: 'cn_leaders',
      name: 'CN Large-Cap Leaders',
      market: 'cn',
      description: '',
      benchmark: '000300',
      symbols: ['600519'],
      sectors: {},
    },
  },
  index_universes: {
    cn_csi300_index: CSI300,
    cn_csi1000_index: { ...CSI300, id: 'cn_csi1000_index', name: 'China A-Share CSI 1000 Index Members', index_code: '000852' },
  },
}

// A backend that predates index universes sends no such key.
const legacy: QuantCatalog = { ...catalog, index_universes: undefined }

const MEMBERSHIP = {
  universe: 'cn_csi300_index',
  index_code: '000300',
  source: 'csindex-cons-file',
  as_of: '2026-11-28',
  point_in_time: false,
  members: 300,
  fetched_at: '2026-12-04T20:07:00+00:00',
  cache_age_hours: 0.1,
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
  caveat: CSI300.caveat,
}

/** The block minus one field, as a server that changed shape would send it. */
function without<T extends object, K extends keyof T>(block: T, field: K): Omit<T, K> {
  return Object.fromEntries(Object.entries(block).filter(([name]) => name !== field)) as Omit<T, K>
}

describe('universe pickers', () => {
  it('lists the presets first and the index universes after them, each with its kind', () => {
    expect(universeOptions(catalog)).toEqual([
      { id: 'us_core_leaders', name: 'US Large-Cap Cross-Sector Leaders', market: 'us', kind: 'preset' },
      { id: 'cn_leaders', name: 'CN Large-Cap Leaders', market: 'cn', kind: 'preset' },
      { id: 'cn_csi300_index', name: 'China A-Share CSI 300 Index Members', market: 'cn', kind: 'index' },
      { id: 'cn_csi1000_index', name: 'China A-Share CSI 1000 Index Members', market: 'cn', kind: 'index' },
    ])
  })

  it('names a universe in Chinese when the catalog states a Chinese name', () => {
    const named: QuantCatalog = {
      ...catalog,
      universes: {
        ...catalog.universes,
        us_core_leaders: { ...catalog.universes.us_core_leaders, name_zh: '美股大盘跨行业龙头(12 只)' },
      },
    }
    expect(universeOptions(named)[0]?.name).toBe('美股大盘跨行业龙头(12 只)')
    // An entry the catalog names only in English keeps its English name.
    expect(universeOptions(named)[1]?.name).toBe('CN Large-Cap Leaders')
  })

  it('keeps working with a catalog that lists presets only', () => {
    expect(universeOptions(legacy).map((option) => option.id)).toEqual(['us_core_leaders', 'cn_leaders'])
    // One group only, so a picker has nothing to separate.
    expect(universeGroups(universeOptions(legacy)).map((group) => group.kind)).toEqual(['preset'])
  })

  it('separates the presets from the index universes when both are listed', () => {
    const groups = universeGroups(universeOptions(catalog))
    expect(groups.map((group) => [group.kind, group.label])).toEqual([
      ['preset', '预设股票池(成分已列出)'],
      ['index', '指数成分股(加载时读取成分)'],
    ])
    expect(groups[1]?.options.map((option) => option.id)).toEqual(['cn_csi300_index', 'cn_csi1000_index'])
  })

  it('names the catalog entry of a selected index universe, and nothing for any other id', () => {
    expect(indexUniverse(catalog, 'cn_csi300_index')).toEqual(CSI300)
    expect(indexUniverse(catalog, 'cn_leaders')).toBeNull()
    expect(indexUniverse(catalog, 'retired_universe')).toBeNull()
    expect(indexUniverse(catalog, null)).toBeNull()
    expect(indexUniverse(legacy, 'cn_csi300_index')).toBeNull()
  })
})

describe('membership of a rebalance', () => {
  it('reads the membership block a rebalance reports, and refuses anything else', () => {
    expect(membershipInSignalMeta({ data_meta: { market: 'cn', membership: MEMBERSHIP } })).toEqual(MEMBERSHIP)
    expect(membershipInSignalMeta(null)).toBeNull()
    expect(membershipInSignalMeta({ data_meta: { market: 'us' } })).toBeNull()
    expect(membershipInSignalMeta({ data_meta: 'not a record' })).toBeNull()
    // A block without the fields the note reads is not shown half-empty.
    expect(membershipInSignalMeta({ data_meta: { membership: { members: '300' } } })).toBeNull()
  })

  it('returns null, rather than throwing, for metadata that carries nulls', () => {
    // A run on a preset reports no membership; a server may also send an explicit null.
    expect(membershipInSignalMeta({ data_meta: null })).toBeNull()
    expect(membershipInSignalMeta({ data_meta: { membership: null } })).toBeNull()
  })

  it('refuses a block that lacks any one of the fields the note reads', () => {
    const partial = [without(MEMBERSHIP, 'universe'), without(MEMBERSHIP, 'index_code'), without(MEMBERSHIP, 'caveat')]
    for (const membership of partial) {
      expect(membershipInSignalMeta({ data_meta: { membership } })).toBeNull()
    }
  })
})

describe('mandate universe options', () => {
  const ids = (listed: QuantCatalog, market: string, current: string | null) =>
    mandateUniverseOptions(listed, market, current).map((option) => option.id)

  it('offers index universes next to the presets of the account market', () => {
    expect(ids(catalog, 'cn', null)).toEqual(['cn_leaders', 'cn_csi300_index', 'cn_csi1000_index'])
    expect(ids(catalog, 'us', null)).toEqual(['us_core_leaders'])
  })

  it('keeps a stored universe selectable when it no longer matches the account, of either kind', () => {
    expect(ids(catalog, 'us', 'cn_csi300_index')).toEqual(['us_core_leaders', 'cn_csi300_index'])
    expect(ids(catalog, 'cn', 'us_core_leaders')).toEqual([
      'cn_leaders',
      'cn_csi300_index',
      'cn_csi1000_index',
      'us_core_leaders',
    ])
  })

  it('lists a stored universe of the account market once, where the catalog still has it', () => {
    expect(ids(catalog, 'cn', 'cn_csi300_index')).toEqual(['cn_leaders', 'cn_csi300_index', 'cn_csi1000_index'])
    expect(ids(catalog, 'cn', 'cn_leaders')).toEqual(['cn_leaders', 'cn_csi300_index', 'cn_csi1000_index'])
    // An id the catalog no longer lists is not offered back, whatever the account.
    expect(ids(catalog, 'cn', 'retired_universe')).toEqual(['cn_leaders', 'cn_csi300_index', 'cn_csi1000_index'])
  })

  it('is unchanged for a catalog that lists presets only', () => {
    expect(ids(legacy, 'us', 'cn_leaders')).toEqual(['us_core_leaders', 'cn_leaders'])
  })
})
