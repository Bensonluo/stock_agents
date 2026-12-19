// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SelectionBufferNote } from './SelectionBufferNote'

const nameOf = (key: string) => (key === 'cross_sectional' ? '横截面多因子' : key)

describe('SelectionBufferNote', () => {
  it('states the buffer and the sleeves it was applied to in Chinese', () => {
    render(
      <SelectionBufferNote
        selectionBuffer={{ buffer: 0.5, strategies: ['cross_sectional'] }}
        nameOf={nameOf}
      />,
    )
    const note = screen.getByRole('status', { name: '选股缓冲' })
    expect(note.textContent).toContain('选股缓冲 · 50%(横截面多因子)')
    expect(note.textContent).toContain('名次仍在入选线的 150% 以内就继续持有')
    expect(note.textContent).not.toContain('Selection Buffer')
  })

  it('lists every sleeve the result names, a key the catalog does not carry kept as it is', () => {
    render(
      <SelectionBufferNote
        selectionBuffer={{ buffer: 0.2, strategies: ['cross_sectional', 'fundamental_value_quality'] }}
        nameOf={nameOf}
      />,
    )
    expect(screen.getByRole('status').textContent).toContain(
      '选股缓冲 · 20%(横截面多因子, fundamental_value_quality)',
    )
  })

  it('reads a sleeve as its key without a namer', () => {
    render(<SelectionBufferNote selectionBuffer={{ buffer: 0.1, strategies: ['momentum'] }} />)
    expect(screen.getByRole('status').textContent).toContain('选股缓冲 · 10%(momentum)')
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
