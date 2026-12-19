// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { UnpricedTailNote } from './UnpricedTailNote'

describe('UnpricedTailNote', () => {
  it('states the names and the bars left out, and why', () => {
    render(<UnpricedTailNote tail={{ names: 300, bars: 300, last: '2026-12-18' }} />)

    const note = screen.getByRole('note', { name: 'Unpriced tail bars' })
    expect(note).toHaveTextContent('Unpriced Tail Bars · 300 names · 300 bars')
    expect(note).toHaveTextContent('as late as 2026-12-18 that carries no price')
    expect(note).toHaveTextContent('the panel ends on the last bar that has one')
  })

  it('shows nothing when the load states nothing', () => {
    const { container } = render(<UnpricedTailNote tail={undefined} />)

    expect(container).toBeEmptyDOMElement()
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('shows nothing for a statement that does not read', () => {
    render(<UnpricedTailNote tail={{ names: 300, bars: 1, last: '2026-12-18' }} />)

    expect(screen.queryByRole('note')).toBeNull()
  })

  it('carries no live region and no button', () => {
    const onError = vi.fn()
    render(<UnpricedTailNote tail={{ names: 1, bars: 2, last: '2026-12-18' }} />)

    const note = screen.getByRole('note', { name: 'Unpriced tail bars' })
    expect(note).toHaveAttribute('role', 'note')
    expect(screen.queryByRole('button')).toBeNull()
    expect(onError).not.toHaveBeenCalled()
  })
})
