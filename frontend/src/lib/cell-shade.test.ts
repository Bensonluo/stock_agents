import { describe, expect, it } from 'vitest'
import { signedShade } from './cell-shade'

describe('signedShade', () => {
  it('is transparent for nothing and for zero, and deepens to full strength at the named size', () => {
    expect(signedShade(null, 0.05)).toBe('transparent')
    expect(signedShade(0, 0.05)).toBe('transparent')
    expect(signedShade(0.01, 0.05)).not.toBe(signedShade(0.02, 0.05))
    expect(signedShade(0.04, 0.05)).not.toBe(signedShade(0.06, 0.05))
    expect(signedShade(0.06, 0.05)).toBe(signedShade(0.6, 0.05))
  })
  it('flips its colour with the sign at the same strength', () => {
    expect(signedShade(0.02, 0.05)).not.toBe(signedShade(-0.02, 0.05))
    expect(signedShade(0.02, 0.05).slice(-5)).toBe(signedShade(-0.02, 0.05).slice(-5))
    expect(signedShade(0.02, 0.05)).toContain('16, 185, 129')
    expect(signedShade(-0.02, 0.05)).toContain('239, 68, 68')
  })
})
