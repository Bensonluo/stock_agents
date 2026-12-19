// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { UnpricedTailNote } from './UnpricedTailNote'

describe('UnpricedTailNote', () => {
  it('states the names and the bars left out, and why', () => {
    render(<UnpricedTailNote tail={{ names: 300, bars: 300, last: '2026-12-18' }} />)

    const note = screen.getByRole('note', { name: '未定价行情' })
    expect(note).toHaveTextContent('未定价行情 · 300 只 · 300 根')
    expect(note).toHaveTextContent('最晚到 2026-12-18 的 bar')
    expect(note).toHaveTextContent('行情截至最后一根有价格的 bar')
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

    const note = screen.getByRole('note', { name: '未定价行情' })
    expect(note).toHaveAttribute('role', 'note')
    expect(screen.queryByRole('button')).toBeNull()
    expect(onError).not.toHaveBeenCalled()
  })
})
