import { describe, expect, it } from 'vitest'
import { weightReasonZh } from './weight-reason-zh'

describe('weightReasonZh', () => {
  it('names each dimension in Chinese and groups the dimensions that share a reason', () => {
    expect(
      weightReasonZh({
        mode: 'static',
        reason: 'fundamental: no summary; technical: no summary; sentiment: no summary',
      }),
    ).toBe('权重保持固定 —— 技术面、基本面、情绪还没有历史记录')
  })

  it('states a short record count with both numbers', () => {
    expect(weightReasonZh({ mode: 'static', reason: 'technical: 4 runs < 12' })).toBe(
      '权重保持固定 —— 技术面历史记录 4 次,不足 12 次',
    )
  })

  it('keeps two different reasons apart in the order they first appear', () => {
    expect(
      weightReasonZh({ mode: 'static', reason: 'technical: no dispersion estimate; sentiment: 3 runs < 12' }),
    ).toBe('权重保持固定 —— 技术面历史记录太少;情绪历史记录 3 次,不足 12 次')
  })

  it('states a refusal that is not per dimension', () => {
    expect(weightReasonZh({ mode: 'static', reason: 'no dimension shows positive measured IC' })).toBe(
      '权重保持固定 —— 各维度的历史 IC 都不为正',
    )
  })

  it('keeps a dimension and a reason it does not know as stated', () => {
    expect(weightReasonZh({ mode: 'static', reason: 'options: something new' })).toBe(
      '权重保持固定 —— options: something new',
    )
  })

  it('reads nothing when the weights are adaptive or state no reason', () => {
    expect(weightReasonZh({ mode: 'adaptive', reason: 'technical: 4 runs < 12' })).toBeNull()
    expect(weightReasonZh({ mode: 'static', reason: null })).toBeNull()
  })
})
