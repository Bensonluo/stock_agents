import { describe, expect, it } from 'vitest'
import { sampleWarningZh } from './sample-warning'

describe('sampleWarningZh', () => {
  it('states nothing when the comparison states no warning', () => {
    expect(sampleWarningZh({ sample_warning: null, overlap_observations: 24 })).toBeNull()
    expect(sampleWarningZh(null)).toBeNull()
  })

  it('restates the overlapping count in Chinese', () => {
    expect(
      sampleWarningZh({ sample_warning: 'Only 7 overlapping return periods', overlap_observations: 7 })
    ).toBe('与基准重叠的收益区间只有 7 个,相对风险比率要等记录更长时才趋于稳定。')
  })

  it('keeps the note when the count is missing', () => {
    expect(sampleWarningZh({ sample_warning: 'Only a few' })).toBe(
      '与基准重叠的收益区间还不多,相对风险比率要等记录更长时才趋于稳定。'
    )
  })
})
