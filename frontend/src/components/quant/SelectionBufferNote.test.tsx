// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SelectionBufferNote } from './SelectionBufferNote'

describe('SelectionBufferNote', () => {
  it('states the buffer and the sleeves it was applied to', () => {
    render(<SelectionBufferNote selectionBuffer={{ buffer: 0.5, strategies: ['cross_sectional'] }} />)
    const note = screen.getByRole('status')
    expect(note.textContent).toContain('Selection Buffer · 50% (cross_sectional)')
    expect(note.textContent).toContain('within 150% of the cut')
    expect(note.textContent).not.toMatch(/\bbest\b|\bonly\b|\bfirst\b/)
  })

  it('lists every sleeve the result names', () => {
    render(
      <SelectionBufferNote
        selectionBuffer={{ buffer: 0.2, strategies: ['cross_sectional', 'fundamental_value_quality'] }}
      />,
    )
    expect(screen.getByRole('status').textContent).toContain(
      '20% (cross_sectional, fundamental_value_quality)',
    )
  })

  it('shows nothing when the result states no buffer', () => {
    const { container } = render(<SelectionBufferNote selectionBuffer={undefined} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('shows nothing for a reading it cannot trust', () => {
    const { container } = render(<SelectionBufferNote selectionBuffer={{ buffer: 0.5 }} />)
    expect(container).toBeEmptyDOMElement()
  })
})
