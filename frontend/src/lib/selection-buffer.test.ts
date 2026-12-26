import { describe, expect, it } from 'vitest'
import {
  expandCandidates,
  readBufferList,
  readSelectionBuffer,
  readSelectionBufferReadout,
} from './selection-buffer'

describe('readSelectionBuffer', () => {
  it('reads a share from 0 to 1', () => {
    expect(readSelectionBuffer('0')).toBe(0)
    expect(readSelectionBuffer('0.25')).toBe(0.25)
    expect(readSelectionBuffer('1')).toBe(1)
  })

  it('refuses a value outside the bounds in words', () => {
    expect(readSelectionBuffer('1.5')).toMatch(/0 到 1 之间/)
    expect(readSelectionBuffer('-0.1')).toMatch(/0 到 1 之间/)
    expect(readSelectionBuffer('abc')).toMatch(/需为数字/)
  })
})

describe('readSelectionBufferReadout', () => {
  it('reads what a result states', () => {
    expect(readSelectionBufferReadout({ buffer: 0.5, strategies: ['cross_sectional'] })).toEqual({
      buffer: 0.5,
      strategies: ['cross_sectional'],
    })
  })

  it('reads nothing from a result that states none or states it wrongly', () => {
    expect(readSelectionBufferReadout(undefined)).toBeNull()
    expect(readSelectionBufferReadout({ buffer: 0, strategies: ['a'] })).toBeNull()
    expect(readSelectionBufferReadout({ buffer: 1.2, strategies: ['a'] })).toBeNull()
    expect(readSelectionBufferReadout({ buffer: 0.5, strategies: [] })).toBeNull()
    expect(readSelectionBufferReadout({ buffer: 0.5, strategies: [1] })).toBeNull()
  })
})

describe('readBufferList', () => {
  it('reads shares above 0 and at most 1, dropping repeats', () => {
    expect(readBufferList('0.25, 0.5,0.25')).toEqual([0.25, 0.5])
    expect(readBufferList('')).toEqual([])
    expect(readBufferList(' , ')).toEqual([])
    expect(readBufferList('0.25，0.5、0.25')).toEqual([0.25, 0.5])
  })

  it('refuses a value that is not such a share, or too many', () => {
    expect(readBufferList('0, 0.5')).toMatch(/大于 0 且不超过 1/)
    expect(readBufferList('1.5')).toMatch(/大于 0 且不超过 1/)
    expect(readBufferList('0.5,,0.2')).toMatch(/大于 0 且不超过 1/)
    expect(readBufferList('0.1, 0.2, 0.3, 0.4, 0.5')).toMatch(/最多尝试 4/)
  })
})

describe('expandCandidates', () => {
  it('keeps each candidate and adds one per buffer', () => {
    expect(expandCandidates(['cross_sectional', 'defensive'], [0.25, 0.5])).toEqual([
      'cross_sectional',
      'defensive',
      'cross_sectional@buffer=0.25',
      'defensive@buffer=0.25',
      'cross_sectional@buffer=0.5',
      'defensive@buffer=0.5',
    ])
  })

  it('names nothing more without a buffer', () => {
    expect(expandCandidates(['cross_sectional'], [])).toEqual(['cross_sectional'])
  })
})
