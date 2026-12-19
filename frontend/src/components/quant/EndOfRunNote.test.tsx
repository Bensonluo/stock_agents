// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EndOfRunNote } from './EndOfRunNote'

const RESULT = { latest_target: { A: 0.6 }, latest_weights: { A: 0.5 }, latest_target_executed: false }

describe('EndOfRunNote', () => {
  it('states the target and the book apart', () => {
    render(<EndOfRunNote result={RESULT} />)

    const note = screen.getByRole('note', { name: 'End of run' })
    expect(note).toHaveTextContent('End of Run · Target 60% invested · Book 50% held')
    expect(note).toHaveTextContent('The run ended before the bar this target trades on')
    expect(note).toHaveTextContent('A paper desk’s live signal reads this target')
  })

  it('shows nothing for a result from before the target was stated', () => {
    const { container } = render(<EndOfRunNote result={{ latest_weights: { A: 0.5 } }} />)

    expect(container).toBeEmptyDOMElement()
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('shows nothing when the book and the target are close', () => {
    render(<EndOfRunNote result={{ latest_target: { A: 0.5 }, latest_weights: { A: 0.496 } }} />)

    expect(screen.queryByRole('note')).toBeNull()
  })
})
