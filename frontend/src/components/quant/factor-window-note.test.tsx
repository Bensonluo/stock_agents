// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { FactorWindowNote } from './FactorWindowNote'

describe('FactorWindowNote', () => {
  it('states the factors that need more bars and what follows', () => {
    render(
      <FactorWindowNote
        nameOf={(key) => (key === 'momentum_12_1' ? '12 月动量' : key)}
        result={{
          tearsheets: {
            momentum_12_1: { factor_name: 'momentum_12_1', min_bars: 253, window_bars: 240 },
            reversal_5d: { factor_name: 'reversal_5d', min_bars: 6, window_bars: 240 },
          },
        }}
      />
    )

    const note = screen.getByRole('note', { name: '因子历史窗口不足' })
    expect(note.textContent).toContain('因子历史窗口不足 · 本窗口 240 根 bar')
    expect(note.textContent).toContain('12 月动量 需要 253 根 bar,这里没有取值。')
    expect(note.textContent).toContain('不参与检验'); expect(note.textContent).toContain('12 月动量 需要 253 根 bar,这里没有取值。')
  })

  it('shows nothing when every factor fits', () => {
    render(<FactorWindowNote result={{ tearsheets: { a: { factor_name: 'a', min_bars: 6, window_bars: 240 } } }} />)

    expect(screen.queryByRole('note', { name: '因子历史窗口不足' })).toBeNull()
  })
})
