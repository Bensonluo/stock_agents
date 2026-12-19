import { describe, expect, it } from 'vitest'
import { sr0HurdleLabel } from './walkforward-readout'

describe('sr0HurdleLabel', () => {
  it('names the count of trials beside the hurdle', () => {
    expect(sr0HurdleLabel(3)).toBe('SR0 Hurdle · 3 trials')
    expect(sr0HurdleLabel(1)).toBe('SR0 Hurdle · 1 trial')
  })

  it('names no count when the result states none it can read', () => {
    for (const value of [undefined, null, 0, -1, 1.5, '3', Number.NaN]) {
      expect(sr0HurdleLabel(value)).toBe('SR0 Hurdle')
    }
  })
})
