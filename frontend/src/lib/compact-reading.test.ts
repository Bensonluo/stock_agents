import { describe, expect, it } from 'vitest'
import { pairsReading } from './compact-reading'

describe('pairsReading', () => {
  it('reads a flat record as named pairs and a date pair as a range', () => {
    expect(pairsReading({ range: ['2025-01-02', '2026-11-30'], selection_bars: 400 }))
      .toBe('起止日期：2025-01-02 至 2026-11-30；选股段 bar 数：400')
  })
  it('restates the one limitation sentence the backend writes in English', () => {
    expect(pairsReading({ bars: 120, selection_may_read: false, limitation: 'starts from cash without pre-test warmup' }))
      .toBe('bar 数：120；选股段是否可读取：false；局限：测试段从现金开始，不用测试段之前的数据预热')
  })
  it('numbers parameter sets and reads their metrics by name', () => {
    expect(pairsReading([{ selection_buffer: 0 }, { selection_buffer: 0.5 }]))
      .toBe('1. 选股缓冲：0；2. 选股缓冲：0.5')
    expect(pairsReading({ total_return: '0.12', sharpe: '1.1' })).toBe('总收益：0.12；夏普比率：1.1')
  })
  it('keeps a key it does not name and states an empty record', () => {
    expect(pairsReading({ commission: '0.0003' })).toBe('commission：0.0003')
    expect(pairsReading({})).toBe('无')
    expect(pairsReading(null)).toBe('无')
  })
  it('names the cost model in Chinese and reads its rates as percents', () => {
    expect(pairsReading({ commission_rate: '0.00003', stamp_tax: '0.001', slippage_rate: '0.0005', min_commission: '5', impact_coeff: '0.5' }))
      .toBe('佣金费率：0.003%；印花税（仅卖出）：0.1%；滑点（买卖两侧各付）：0.05%；单笔最低佣金：5；冲击成本系数：0.5')
    expect(pairsReading({ side: 'buy', symbol: '600000' })).toBe('方向：买入；代码：600000')
  })
})
