// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { FoldConsistencyNote } from './FoldConsistencyNote'

describe('FoldConsistencyNote', () => {
  it('states how many folds made money and the spread of their returns', () => {
    const folds = [
      { fold: 0, test_return: 0.02 },
      { fold: 1, test_return: 0.04 },
      { fold: 2, test_return: -0.02 },
    ]
    render(<FoldConsistencyNote folds={folds} />)
    expect(screen.getByRole('note').textContent).toBe(
      'Fold Consistency · 2 of 3 folds made money (66.7%); fold returns spread 3.06 percentage points (sample std)',
    )
  })

  it('renders nothing without a fold that states a return', () => {
    const { container } = render(<FoldConsistencyNote folds={[{ fold: 0 }]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('leaves the spread out when one fold states a return', () => {
    render(<FoldConsistencyNote folds={[{ fold: 0, test_return: 0.04 }]} />)
    expect(screen.getByRole('note').textContent).toBe('Fold Consistency · 1 of 1 folds made money (100.0%)')
  })
})
