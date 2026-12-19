// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EndOfRunNote } from './EndOfRunNote'

const RESULT = { latest_target: { A: 0.6 }, latest_weights: { A: 0.5 }, latest_target_executed: false }

describe('EndOfRunNote', () => {
  it('states the target and the book apart', () => {
    render(<EndOfRunNote result={RESULT} />)

    const note = screen.getByRole('note', { name: '期末对照' })
    expect(note).toHaveTextContent('期末对照 · 目标仓位 60% · 实际持仓 50%')
    expect(note).toHaveTextContent('在目标要成交的那根 bar 之前就结束了')
    expect(note).toHaveTextContent('模拟盘的实时信号读的是这个目标')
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
