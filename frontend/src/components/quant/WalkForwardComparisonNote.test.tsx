// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { WalkForwardComparisonNote } from './WalkForwardComparisonNote'

afterEach(cleanup)
describe('walk-forward comparison disclosure', () => {
  it('explains the tested dates and transition-cost limitation', () => {
    render(<WalkForwardComparisonNote status="available" />)
    const note = screen.getByRole('note', { name: '样本外比较范围' })
    expect(note).toHaveTextContent('隔离和禁运期间不计收益')
    expect(note).toHaveTextContent('没有计入策略之间切换持仓的额外成本')
    expect(note).toHaveTextContent('包含各折首日收益')
  })

  it('distinguishes an absent benchmark from missing aligned prices', () => {
    const { rerender } = render(<WalkForwardComparisonNote status="not_provided" />)
    expect(screen.getByRole('note')).toHaveTextContent('未提供基准或基准数据未加载')
    rerender(<WalkForwardComparisonNote status="incomplete_prices" />)
    expect(screen.getByRole('note')).toHaveTextContent('前一交易日收盘价缺失或无效')
    expect(screen.getByRole('note')).not.toHaveTextContent('未提供基准或基准数据未加载')
    rerender(<WalkForwardComparisonNote status="no_test_periods" />)
    expect(screen.getByRole('note')).toHaveTextContent('没有可用于比较的样本外检验区间')
  })
})
