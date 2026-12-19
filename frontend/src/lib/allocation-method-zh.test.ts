import { describe, expect, it } from 'vitest'
import { allocationMethodZh } from './allocation-method-zh'

describe('allocationMethodZh', () => {
  it('names an allocation method in Chinese', () => {
    expect(allocationMethodZh('equal')).toBe('等权')
    expect(allocationMethodZh('inv_vol')).toBe('反波动率加权')
    expect(allocationMethodZh('risk_parity')).toBe('风险平价')
    expect(allocationMethodZh('hrp')).toBe('分层风险平价')
    expect(allocationMethodZh('static')).toBe('固定策略权重')
  })

  it('shows a method this build does not list as it was stated', () => {
    expect(allocationMethodZh('min_variance')).toBe('min_variance')
  })
})
