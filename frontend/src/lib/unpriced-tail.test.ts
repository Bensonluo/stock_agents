import { describe, expect, it } from 'vitest'
import { readUnpricedTail, unpricedTailLine, unpricedTailLines } from './unpriced-tail'

const DAY = { names: 300, bars: 301, last: '2026-12-18' }

describe('readUnpricedTail', () => {
  it('reads the names, the bars and the latest date left out', () => {
    expect(readUnpricedTail(DAY)).toEqual(DAY)
  })

  it.each([
    undefined,
    null,
    'none',
    {},
    { names: 0, bars: 0, last: '2026-12-18' },
    { names: 300, bars: 0, last: '2026-12-18' },
    { names: 2.5, bars: 3, last: '2026-12-18' },
    { names: 300, bars: 299, last: '2026-12-18' },
    { names: 300, bars: 300 },
    { names: 300, bars: 300, last: 20261218 },
    { names: 300, bars: 300, last: '18 Dec 2026' },
  ])('reads nothing from %j', (raw) => {
    expect(readUnpricedTail(raw)).toBeNull()
  })
})

describe('unpricedTailLines', () => {
  it('counts the names and the bars apart and names the latest date', () => {
    expect(unpricedTailLines(readUnpricedTail(DAY)!)).toEqual([
      '未定价行情 · 300 只 · 301 根',
      '数据源在这些股票的行情末尾给出了最晚到 2026-12-18 的 bar,但其中没有价格。这些 bar 已被留下,行情截至最后一根有价格的 bar。',
    ])
  })

  it('uses the singular for one name and one bar', () => {
    expect(unpricedTailLines({ names: 1, bars: 1, last: '2026-06-18' })[0]).toBe(
      '未定价行情 · 1 只 · 1 根',
    )
  })
})

describe('unpricedTailLine', () => {
  it('states the bars in one line', () => {
    expect(unpricedTailLine({ unpriced_tail_bars: DAY })).toBe(
      '未定价行情:301 根 / 300 只,最晚到 2026-12-18,已被留下; 行情截至最后一根有价格的 bar。',
    )
  })

  it.each([{}, { unpriced_tail_bars: null }, { unpriced_tail_bars: { names: 1 } }])(
    'states nothing for %j',
    (dataMeta) => {
      expect(unpricedTailLine(dataMeta)).toBe('')
    },
  )
})
