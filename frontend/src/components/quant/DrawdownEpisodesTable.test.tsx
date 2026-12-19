// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { DrawdownEpisodesTable } from './DrawdownEpisodesTable'

const episode = {
  peak_date: '2024-03-20',
  trough_date: '2024-04-15',
  recovery_date: null,
  depth: 0.0812,
  bars_to_trough: 18,
  bars_to_recover: null,
  sleeve_contributions: null,
}

describe('DrawdownEpisodesTable', () => {
  it('lists each episode with the sleeves that made the fall, largest loss first', () => {
    render(
      <DrawdownEpisodesTable
        episodes={[
          { ...episode, sleeve_contributions: { trend: -0.031, momentum: 0.004, value: -0.0122 } },
        ]}
      />,
    )
    const row = within(screen.getByRole('table', { name: 'Deepest Drawdowns' })).getAllByRole<HTMLTableRowElement>('row')[1]

    expect(screen.getByRole('columnheader', { name: 'Sleeves over the Fall' })).toBeTruthy()
    expect(row.cells[6].textContent).toBe('trend -3.10% · value -1.22% · momentum +0.40%')
  })

  it('adds no sleeve column when the result states none', () => {
    render(<DrawdownEpisodesTable episodes={[episode]} />)

    expect(screen.queryByRole('columnheader', { name: 'Sleeves over the Fall' })).toBeNull()
  })

  it('says when the sleeve book moved further than the equity did', () => {
    render(
      <DrawdownEpisodesTable
        episodes={[{ ...episode, sleeve_contributions: { trend: -0.1 }, sleeve_blend: -0.1 }]}
      />,
    )

    expect(
      screen.getByText(/sleeve book moved -10.00% over a fall the equity took 8.12%/),
    ).toBeTruthy()
  })
})
