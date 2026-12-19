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
      '折一致性 · 3 折中 2 折赚钱 (66.7%);各折收益的离散度 3.06 个百分点(样本标准差)',
    )
  })

  it('renders nothing without a fold that states a return', () => {
    const { container } = render(<FoldConsistencyNote folds={[{ fold: 0 }]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('leaves the spread out when one fold states a return', () => {
    render(<FoldConsistencyNote folds={[{ fold: 0, test_return: 0.04 }]} />)
    expect(screen.getByRole('note').textContent).toBe('折一致性 · 1 折中 1 折赚钱 (100.0%)')
  })
})
