import { describe, expect, it } from 'vitest'
import { inactiveReasonZh, keyAsName, sleeveNamer } from './sleeve-names'

const strategies = [
  { id: 'cross_sectional', name: 'Cross-Sectional Multi-Factor', name_zh: '横截面多因子' },
  { id: 'defensive', name: 'Defensive Risk Parity / HRP' },
]

describe('inactiveReasonZh', () => {
  it('reads the reasons a sleeve sits out in Chinese and keeps one it does not know', () => {
    expect(inactiveReasonZh('insufficient_history')).toBe('历史长度不够')
    expect(inactiveReasonZh('missing_fundamentals')).toBe('缺少基本面数据')
    expect(inactiveReasonZh('no_assets')).toBe('no_assets')
  })
})

describe('sleeveNamer', () => {
  it('reads a sleeve key as the Chinese name the catalog states', () => {
    expect(sleeveNamer(strategies)('cross_sectional')).toBe('横截面多因子')
  })

  it('keeps the catalog name when it states no Chinese one, and the key when the catalog has none', () => {
    const nameOf = sleeveNamer(strategies)
    expect(nameOf('defensive')).toBe('Defensive Risk Parity / HRP')
    expect(nameOf('momentum')).toBe('momentum')
  })

  it('reads every key as itself without a catalog', () => {
    expect(sleeveNamer(undefined)('dual_momentum')).toBe('dual_momentum')
    expect(keyAsName('dual_momentum')).toBe('dual_momentum')
  })
})
