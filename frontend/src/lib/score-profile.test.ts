import { describe, expect, it } from 'vitest'
import { scoreProfileZh } from './score-profile'

const parts = [
  { label: '盈利能力', value: 71 },
  { label: '估值', value: 30 },
  { label: '财务健康', value: 66 },
  { label: '成长', value: 41 },
]

describe('scoreProfileZh', () => {
  it('names the part that scores higher and the one that scores lower', () => {
    expect(scoreProfileZh(parts)).toBe('四项之中，盈利能力得分较高（71 / 100），估值得分较低（30 / 100）。')
  })

  it('reads two parts as they are', () => {
    expect(scoreProfileZh([{ label: '估值', value: 20 }, { label: '成长', value: 55 }])).toBe(
      '四项之中，成长得分较高（55 / 100），估值得分较低（20 / 100）。',
    )
  })

  it('states nothing under two parts or when the parts do not differ', () => {
    expect(scoreProfileZh(parts.slice(0, 1))).toBeNull()
    expect(scoreProfileZh([parts[0], { label: '估值', value: 71 }])).toBeNull()
  })
})
