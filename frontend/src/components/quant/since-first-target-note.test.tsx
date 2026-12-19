// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { SinceFirstTargetNote } from './SinceFirstTargetNote'

const RESULT = {
  since_first_target: {
    date: '2025-07-01',
    bars_before: 130,
    bars: 355,
    total_return: 0.12,
    sharpe: 1.2,
    max_drawdown: 0.11,
    benchmark_total_return: null,
    benchmark_bars: null,
    excess_vs_benchmark: null,
  },
}

describe('SinceFirstTargetNote', () => {
  it('states the reading of the run from its first target on', () => {
    render(<SinceFirstTargetNote result={RESULT} />)

    const note = screen.getByRole('note', { name: '从首个目标日起' })
    expect(note).toHaveTextContent('从首个目标日起 · 2025-07-01')
    expect(note).toHaveTextContent('它之前有 130 根 bar 的预热,全部为现金。')
    expect(note).toHaveTextContent('收益 12.00% · 夏普比率 1.20 · 最大回撤 11.00%')
  })

  it('shows nothing when the result states no reading', () => {
    const { container } = render(<SinceFirstTargetNote result={{}} />)

    expect(container).toBeEmptyDOMElement()
  })
})
