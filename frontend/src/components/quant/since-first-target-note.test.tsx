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

    const note = screen.getByRole('note', { name: 'Since the first target' })
    expect(note).toHaveTextContent('Since the First Target · from 2025-07-01')
    expect(note).toHaveTextContent('130 bars of warm-up came before it, all cash.')
    expect(note).toHaveTextContent('return 12.00% · Sharpe 1.20 · max drawdown 11.00%')
  })

  it('shows nothing when the result states no reading', () => {
    const { container } = render(<SinceFirstTargetNote result={{}} />)

    expect(container).toBeEmptyDOMElement()
  })
})
