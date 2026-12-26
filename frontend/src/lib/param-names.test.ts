import { describe, expect, it } from 'vitest'
import { formatParamsZh, paramNameZh } from './param-names'

describe('parameter names', () => {
  it('names a parameter as the form field the reader filled in', () => {
    expect(paramNameZh('sma_short')).toBe('短周期')
    expect(formatParamsZh({ sma_short: 20, sma_long: 50 })).toBe('短周期 20 · 长周期 50')
  })

  it('keeps a name it does not list as the engine stated it', () => {
    expect(paramNameZh('window')).toBe('window')
    expect(formatParamsZh({ window: 3 })).toBe('window 3')
  })
})
