// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { PeriodReturnTable } from './PeriodReturnTable'

// Six months of 2024: three gaining, one losing, one flat, then a gap with no close.
const points = [
  { date: '2024-01-02', equity: 100 },
  { date: '2024-01-31', equity: 101 },
  { date: '2024-02-29', equity: 103 },
  { date: '2024-03-31', equity: 100.94 },
  { date: '2024-04-30', equity: 100.94 },
  { date: '2024-05-31', equity: 103.97 },
]

// The background colour of a cell as jsdom reports it; its last number is the opacity.
const bg = (name: string | RegExp, cell: number) =>
  getComputedStyle(screen.getByRole<HTMLTableRowElement>("row", { name }).cells[cell]).backgroundColor
const opacity = (colour: string) => parseFloat(colour.match(/[\d.]+\)$/)?.[0] ?? '0')

describe('PeriodReturnTable', () => {
  it('shades each cell by the size and sign of its return and leaves a flat month unshaded', () => {
    render(<PeriodReturnTable points={points} />)
    const table = screen.getByRole('table', { name: 'Period Returns' })
    expect(table.textContent).toContain('3.97%')
    expect(bg(/^2024/, 1)).toContain('16, 185, 129')
    expect(bg(/^2024/, 2)).toContain('16, 185, 129')
    expect(bg(/^2024/, 3)).toContain('239, 68, 68')
    expect(opacity(bg(/^2024/, 4))).toBe(0)
    expect(bg(/^2024/, 5)).toContain('16, 185, 129')
    expect(bg(/^2024/, 13)).toContain('16, 185, 129')
  })

  it('shades a larger gain more deeply than a smaller one', () => {
    render(<PeriodReturnTable points={points} />)
    expect(opacity(bg(/^2024/, 5))).toBeGreaterThan(opacity(bg(/^2024/, 1)))
  })

  it('shows nothing for a curve without a usable close', () => {
    const { container } = render(<PeriodReturnTable points={[]} />)
    expect(container.textContent).toBe('')
  })
})
