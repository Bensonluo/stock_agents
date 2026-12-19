import { describe, expect, it } from 'vitest'

import { readWalkForwardEfficiency, wfeLabel } from './walk-forward-efficiency'

describe('readWalkForwardEfficiency', () => {
  it('reads nothing from a result that states none', () => {
    expect(readWalkForwardEfficiency({})).toBeNull()
    expect(readWalkForwardEfficiency({ walk_forward_efficiency: null })).toBeNull()
    expect(readWalkForwardEfficiency({ walk_forward_efficiency: { ratio: 0.5 } })).toBeNull()
    expect(
      readWalkForwardEfficiency({ walk_forward_efficiency: { ratio: NaN, folds_read: 1, folds_total: 2 } }),
    ).toBeNull()
  })

  it('reads a stated ratio and names the folds it was read over', () => {
    const reading = readWalkForwardEfficiency({
      walk_forward_efficiency: { ratio: 0.624, folds_read: 3, folds_total: 6 },
    })
    expect(reading?.ratio).toBeCloseTo(0.624, 10)
    expect(wfeLabel(reading!)).toBe('WF Efficiency · 3 of 6 folds')
    expect(wfeLabel({ ratio: 0.624, foldsRead: 1, foldsTotal: 1 })).toBe('WF Efficiency · 1 of 1 fold')
  })
})
