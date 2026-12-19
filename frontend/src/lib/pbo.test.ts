import { describe, expect, it } from 'vitest'
import { pboLowerHalfSplits, pboVerdict, readPbo } from './pbo'

const BLOCK = { pbo: 0.25, combinations: 20, blocks: 6, blocks_left_out: 1, strategies: 4, median_logit: -0.3 }

describe('readPbo', () => {
  it('reads the counts', () => {
    expect(readPbo({ pbo: BLOCK })).toEqual({
      pbo: 0.25,
      combinations: 20,
      blocks: 6,
      blocksLeftOut: 1,
      strategies: 4,
      medianLogit: -0.3,
    })
  })

  it('returns null when the result states none or a share outside [0, 1]', () => {
    expect(readPbo({ pbo: null })).toBeNull()
    expect(readPbo({})).toBeNull()
    expect(readPbo({ pbo: { ...BLOCK, pbo: 1.2 } })).toBeNull()
    expect(readPbo({ pbo: { ...BLOCK, combinations: 0 } })).toBeNull()
  })
})

describe('pboVerdict', () => {
  it('states the splits and what the count rests on', () => {
    const reading = readPbo({ pbo: BLOCK })!

    expect(pboLowerHalfSplits(reading)).toBe(5)
    expect(pboVerdict(reading)).toBe(
      'In 5 of 20 splits the candidate that led in sample ranked in the lower half out of sample, among 4 candidates over 6 out-of-sample blocks. 1 block of the run could not be used. On median the in-sample leaders ranked below the middle out of sample.'
    )
  })

  it('names no left-out block and an even ranking when there are none', () => {
    const reading = readPbo({ pbo: { ...BLOCK, blocks_left_out: 0, median_logit: 0 } })!

    expect(pboVerdict(reading)).toBe(
      'In 5 of 20 splits the candidate that led in sample ranked in the lower half out of sample, among 4 candidates over 6 out-of-sample blocks. The in-sample leaders ranked evenly above and below the median out of sample.'
    )
  })
})
