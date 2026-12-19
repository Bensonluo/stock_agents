// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  type FactorEvalResponse,
  type QuantBacktestResponse,
  type QuantCatalog,
  type QuantMembershipMeta,
  type WalkForwardResponse,
} from '@/lib/quant-api'
import { FactorLabPanel } from './FactorLabPanel'
import { IndexMembershipNote } from './IndexMembershipNote'
import { MultiStrategyPanel } from './MultiStrategyPanel'
import { UniverseSelect } from './UniverseSelect'
import { WalkForwardPanel } from './WalkForwardPanel'

const CSI300 = {
  id: 'cn_csi300_index',
  name: 'China A-Share CSI 300 Index Members',
  market: 'cn',
  description: 'The published members of the CSI 300: large, liquid A-shares.',
  benchmark: '000001.SS',
  index_code: '000300',
  point_in_time: false,
  caveat: 'Latest published index membership, not point-in-time.',
}

const CATALOG: QuantCatalog = {
  factors: [
    {
      name: 'momentum_6_1',
      family: 'momentum',
      min_bars: 126,
      description: '6-1 month momentum.',
      requires_fundamentals: false,
    },
  ],
  strategies: [
    {
      id: 'cross_sectional',
      name: 'Cross-Sectional Multi-Factor',
      family: 'cross_sectional',
      description: 'Price-volume alpha.',
      requires_fundamentals: false,
    },
  ],
  allocation_methods: ['equal', 'risk_parity'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '12 US stocks.',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT'],
      sectors: { AAPL: 'Technology', MSFT: 'Technology' },
    },
  },
  index_universes: {
    cn_csi300_index: CSI300,
    cn_csi1000_index: { ...CSI300, id: 'cn_csi1000_index', index_code: '000852', name: 'China A-Share CSI 1000 Index Members' },
  },
}

// A backend that predates index universes sends no such key.
const LEGACY: QuantCatalog = { ...CATALOG, index_universes: undefined }

const MEMBERSHIP: QuantMembershipMeta = {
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

const PRESET_IDS = ['us_core_leaders']
const INDEX_IDS = ['cn_csi300_index', 'cn_csi1000_index']

function optionTexts(select: HTMLElement): string[] {
  return within(select)
    .getAllByRole('option')
    .map((option) => option.textContent ?? '')
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('UniverseSelect', () => {
  it('separates the presets from the index universes and names the market of each', () => {
    render(
      <UniverseSelect id="pick" label="Universe" value="" onValue={vi.fn()} catalog={CATALOG} showMarket />
    )
    const select = screen.getByLabelText('Universe')

    const groups = Array.from(select.querySelectorAll('optgroup'))
    expect(groups.map((group) => group.label)).toEqual([
      '预设股票池(成分已列出)',
      '指数成分股(加载时读取成分)',
    ])
    expect(optionTexts(select)).toEqual([
      'US Large-Cap Cross-Sector Leaders (美股)',
      'China A-Share CSI 300 Index Members (A 股)',
      'China A-Share CSI 1000 Index Members (A 股)',
    ])
  })

  it('renders one flat list, with a leading option, for a catalog that lists presets only', () => {
    render(
      <UniverseSelect
        id="pick"
        label="Universe"
        value=""
        onValue={vi.fn()}
        catalog={LEGACY}
        placeholder="Choose a universe"
      />
    )
    const select = screen.getByLabelText('Universe')

    expect(select.querySelectorAll('optgroup')).toHaveLength(0)
    expect(optionTexts(select)).toEqual(['Choose a universe', 'US Large-Cap Cross-Sector Leaders'])
    expect(select.getAttribute('aria-describedby')).toBeNull()
  })

  it('describes a selected index universe and ties the hint to the select', () => {
    render(
      <UniverseSelect
        id="pick"
        label="Universe"
        value="cn_csi300_index"
        onValue={vi.fn()}
        catalog={CATALOG}
      />
    )
    const select = screen.getByLabelText('Universe')
    const hint = document.getElementById('pick-hint')

    expect(select.getAttribute('aria-describedby')).toBe('pick-hint')
    expect(hint?.textContent).toContain(CSI300.description)
    expect(hint?.textContent).toContain(CSI300.caveat)
    // The caveat is not a second membership note: the result area owns that role.
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('describes a selected index universe in Chinese when the catalog states it in Chinese', () => {
    const named: QuantCatalog = {
      ...CATALOG,
      index_universes: {
        ...CATALOG.index_universes,
        cn_csi300_index: { ...CSI300, description_zh: '沪深 300 的公布成分。', caveat_zh: '成分取最新名单。' },
      },
    }
    render(<UniverseSelect id="pick" label="Universe" value="cn_csi300_index" onValue={vi.fn()} catalog={named} />)
    const hint = document.getElementById('pick-hint')?.textContent ?? ''
    expect(hint).toContain('沪深 300 的公布成分。')
    expect(hint).toContain('成分取最新名单。')
    expect(hint).not.toContain(CSI300.description)
  })

  it('reports an index universe picked from its group', () => {
    const onValue = vi.fn()
    render(<UniverseSelect id="pick" label="Universe" value="" onValue={onValue} catalog={CATALOG} />)

    fireEvent.change(screen.getByLabelText('Universe'), { target: { value: 'cn_csi1000_index' } })

    expect(onValue).toHaveBeenCalledWith('cn_csi1000_index')
  })

  it('keeps the tighter label gap of a dense form when asked, and the panel gap otherwise', () => {
    const props = { id: 'pick', label: 'Universe', value: '', onValue: vi.fn(), catalog: LEGACY }
    const wrapperOf = () => screen.getByLabelText('Universe').parentElement?.className

    const { unmount } = render(<UniverseSelect {...props} />)
    expect(wrapperOf()).toBe('space-y-1.5')
    unmount()

    render(<UniverseSelect {...props} dense />)
    expect(wrapperOf()).toBe('space-y-1')
  })
})

describe('IndexMembershipNote', () => {
  it('stays hidden without a membership', () => {
    const { container, rerender } = render(<IndexMembershipNote membership={null} />)
    expect(container.firstChild).toBeNull()

    rerender(<IndexMembershipNote />)
    expect(container.firstChild).toBeNull()
  })

  it('states where the members came from and that the list is not point-in-time', () => {
    render(<IndexMembershipNote membership={MEMBERSHIP} />)
    const note = screen.getByRole('note', { name: '指数成分股' })

    expect(note.textContent).toContain('300 只成分股')
    expect(note.textContent).toContain('000300')
    expect(note.textContent).toContain('2026-11-28')
    expect(note.textContent).toContain('100% 的成分股有分类,共 26 个行业。')
    expect(note.textContent).toContain(CSI300.caveat)
    expect(note.textContent).toContain('幸存者偏差')
    expect(note.textContent).not.toContain('未能刷新')
  })

  it('says when no industry classification was available', () => {
    render(
      <IndexMembershipNote
        membership={{
          ...MEMBERSHIP,
          sector_source: null,
          sector_fetched_at: null,
          sector_coverage: null,
          sector_count: 0,
          industries_answered: null,
        }}
      />
    )
    expect(screen.getByRole('note', { name: '指数成分股' }).textContent).toContain(
      '没有可用的行业分类。'
    )
  })

  it('states why no industry classification was available, when the load says', () => {
    const reason =
      'the Shenwan level-1 sector map could not be loaded ' +
      '(only 5 of 31 industries answered (24 raised, 2 came back empty)) and no copy is stored'
    const missing = { ...MEMBERSHIP, sector_source: null, sector_missing_reason: reason }
    render(<IndexMembershipNote membership={missing} />)

    const text = screen.getByRole('note', { name: '指数成分股' }).textContent
    expect(text).toContain(`没有可用的行业分类(${reason})。`)
  })

  it('leaves out a reason that is not text', () => {
    const mistyped = { ...MEMBERSHIP, sector_source: null, sector_missing_reason: 31 }
    const membership = mistyped as unknown as QuantMembershipMeta
    render(<IndexMembershipNote membership={membership} />)

    const text = screen.getByRole('note', { name: '指数成分股' }).textContent
    expect(text).toContain('没有可用的行业分类。')
    expect(text).not.toContain('available (')
  })

  it('says when the provider published no list date', () => {
    render(<IndexMembershipNote membership={{ ...MEMBERSHIP, as_of: null }} />)

    expect(screen.getByRole('note', { name: '指数成分股' }).textContent).toContain(
      '名单日期 未公布'
    )
  })

  it('treats a classification that lacks either of its fields as none', () => {
    const partial = [
      { ...MEMBERSHIP, sector_source: null },
      { ...MEMBERSHIP, sector_coverage: null },
    ]
    for (const membership of partial) {
      const { unmount } = render(<IndexMembershipNote membership={membership} />)
      const text = screen.getByRole('note', { name: '指数成分股' }).textContent

      expect(text).toContain('没有可用的行业分类。')
      expect(text).not.toContain('%')
      unmount()
    }
  })

  it('uses the singular for a list whose members all sit in one industry', () => {
    render(<IndexMembershipNote membership={{ ...MEMBERSHIP, sector_count: 1 }} />)

    expect(screen.getByRole('note', { name: '指数成分股' }).textContent).toContain(
      '共 1 个行业。'
    )
  })

  it('marks lists that could not be refreshed, each with its own reason and the age of the copy', () => {
    render(
      <IndexMembershipNote
        membership={{
          ...MEMBERSHIP,
          cache_age_hours: 30.5,
          members_stale: true,
          stale_reason: 'source failed (TimeoutError)',
          sectors_stale: true,
          sector_stale_reason: 'swsresearch.com unreachable',
        }}
      />
    )
    const text = screen.getByRole('note', { name: '指数成分股' }).textContent

    expect(text).toContain(
      '成分股名单未能刷新(source failed (TimeoutError)); 使用的副本已是 30.5 小时前的。'
    )
    expect(text).toContain('行业分类未能刷新(swsresearch.com unreachable)。')
  })
})

const RESEARCH_PANELS = [
  {
    label: 'FactorLabPanel',
    render: () => <FactorLabPanel catalog={CATALOG} />,
    run: '开始检验',
    spy: () => vi.spyOn(QUANT_API, 'evaluateFactors').mockReturnValue(new Promise<FactorEvalResponse>(() => {})),
  },
  {
    label: 'WalkForwardPanel',
    render: () => <WalkForwardPanel catalog={CATALOG} />,
    run: /开始滚动前推检验/i,
    spy: () => vi.spyOn(QUANT_API, 'runWalkForward').mockReturnValue(new Promise<WalkForwardResponse>(() => {})),
  },
  {
    label: 'MultiStrategyPanel',
    render: () => <MultiStrategyPanel catalog={CATALOG} />,
    run: '开始组合回测',
    spy: () => vi.spyOn(QUANT_API, 'runBacktest').mockReturnValue(new Promise<QuantBacktestResponse>(() => {})),
  },
]

describe('research pickers', () => {
  it.each(RESEARCH_PANELS)('$label offers the index universes after the presets', (panel) => {
    render(panel.render())
    const select = screen.getByLabelText('股票池')

    // The first preset stays the default: nothing changes for a run that never touches the picker.
    expect((select as HTMLSelectElement).value).toBe('us_core_leaders')
    expect(
      within(select)
        .getAllByRole('option')
        .map((option) => (option as HTMLOptionElement).value)
    ).toEqual([...PRESET_IDS, ...INDEX_IDS])
    expect(within(select).getByText(`${CSI300.name} (A 股)`)).toBeInTheDocument()
  })

  it.each(RESEARCH_PANELS)('$label runs on the index universe that was picked', async (panel) => {
    // Each run above is left pending: what leaves the browser is the subject, not what comes back.
    const spy = panel.spy()
    render(panel.render())

    fireEvent.change(screen.getByLabelText('股票池'), { target: { value: 'cn_csi300_index' } })
    fireEvent.click(screen.getByRole('button', { name: panel.run }))

    await waitFor(() => expect(spy).toHaveBeenCalledTimes(1))
    expect(spy.mock.calls[0]?.[0]).toMatchObject({ universe: 'cn_csi300_index' })
    expect(spy.mock.calls[0]?.[0].symbols).toBeUndefined()
  })
})
