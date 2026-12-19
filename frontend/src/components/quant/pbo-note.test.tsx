// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { PboNote } from './PboNote'

const RESULT = { pbo: { pbo: 0.5, combinations: 10, blocks: 6, blocks_left_out: 1, strategies: 4, median_logit: -0.2 } }

describe('PboNote', () => {
  it('states the share and the splits it rests on', () => {
    render(<PboNote result={RESULT} />)

    const note = screen.getByRole('note', { name: 'Probability of backtest overfitting' })
    expect(note.textContent).toContain('50.0% (10 splits)')
    expect(note.textContent).toContain('In 5 of 10 splits')
  })

  it('shows nothing when the result states none', () => {
    render(<PboNote result={{ pbo: null }} />)

    expect(screen.queryByRole('note', { name: 'Probability of backtest overfitting' })).toBeNull()
  })
})
