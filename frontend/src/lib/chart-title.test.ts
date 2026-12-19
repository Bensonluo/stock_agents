import { describe, expect, it } from 'vitest'

import { chartTitleWithWindow, omegaPointLine } from './chart-title'

describe('chart title', () => {
  it('states the window in the language of the title', () => {
    expect(chartTitleWithWindow('样本外滚动夏普比率', 126)).toBe('样本外滚动夏普比率(126 根 bar)')
    expect(chartTitleWithWindow('Rolling Sharpe', 126)).toBe('Rolling Sharpe (126 bars)')
  })

  it('states a one-point Omega curve in the language of the title', () => {
    expect(omegaPointLine('样本外 Omega 曲线', 0.62)).toBe(
      '样本外 Omega 曲线:0% 门槛处的 Omega 为 0.62x,没有哪根 bar 越过更高的门槛。',
    )
    expect(omegaPointLine('Omega Curve', 0.62)).toBe(
      'Omega Curve: Omega 0.62x at a 0% threshold; no bar clears a higher one.',
    )
  })
})
