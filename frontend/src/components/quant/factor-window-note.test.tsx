// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { FactorWindowNote } from './FactorWindowNote'

describe('FactorWindowNote', () => {
  it('states the factors that need more bars and what follows', () => {
    render(
      <FactorWindowNote
        result={{
          tearsheets: {
            momentum_12_1: { factor_name: 'momentum_12_1', min_bars: 253, window_bars: 240 },
            reversal_5d: { factor_name: 'reversal_5d', min_bars: 6, window_bars: 240 },
          },
        }}
      />
    )

    const note = screen.getByRole('note', { name: 'Factor window too short' })
    expect(note.textContent).toContain('Factor Window Too Short · 240 bars in this window')
    expect(note.textContent).toContain('momentum_12_1 needs 253 bars and has no value here.')
    expect(note.textContent).toContain('take part in no test')
  })

  it('shows nothing when every factor fits', () => {
    render(<FactorWindowNote result={{ tearsheets: { a: { factor_name: 'a', min_bars: 6, window_bars: 240 } } }} />)

    expect(screen.queryByRole('note', { name: 'Factor window too short' })).toBeNull()
  })
})
