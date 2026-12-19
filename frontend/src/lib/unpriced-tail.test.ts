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
      'Unpriced Tail Bars · 300 names · 301 bars',
      'The source ended those histories with a bar as late as 2026-12-18 that carries no price. ' +
        'The bars were left out, and the panel ends on the last bar that has one.',
    ])
  })

  it('uses the singular for one name and one bar', () => {
    expect(unpricedTailLines({ names: 1, bars: 1, last: '2026-06-18' })[0]).toBe(
      'Unpriced Tail Bars · 1 name · 1 bar',
    )
  })
})

describe('unpricedTailLine', () => {
  it('states the bars in one line', () => {
    expect(unpricedTailLine({ unpriced_tail_bars: DAY })).toBe(
      'Unpriced tail bars: 301 bars in 300 names, as late as 2026-12-18, were left out; ' +
        'the panel ends on the last bar that has a price.',
    )
  })

  it.each([{}, { unpriced_tail_bars: null }, { unpriced_tail_bars: { names: 1 } }])(
    'states nothing for %j',
    (dataMeta) => {
      expect(unpricedTailLine(dataMeta)).toBe('')
    },
  )
})
