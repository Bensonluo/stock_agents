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
    const row = within(screen.getByRole('table', { name: '最深回撤' })).getAllByRole<HTMLTableRowElement>('row')[1]

    expect(screen.getByRole('columnheader', { name: '各策略在下跌中的贡献' })).toBeTruthy()
    expect(row.cells[6].textContent).toBe('trend -3.10% · value -1.22% · momentum +0.40%')
  })

  it('reads each sleeve as the name a namer gives it', () => {
    render(
      <DrawdownEpisodesTable
        episodes={[{ ...episode, sleeve_contributions: { trend: -0.031, momentum: 0.004 } }]}
        nameOf={(key) => (key === 'trend' ? '趋势' : key)}
      />,
    )
    const row = within(screen.getByRole('table', { name: '最深回撤' })).getAllByRole<HTMLTableRowElement>('row')[1]
    expect(row.cells[6].textContent).toBe('趋势 -3.10% · momentum +0.40%')
  })

  it('adds no sleeve column when the result states none', () => {
    render(<DrawdownEpisodesTable episodes={[episode]} />)

    expect(screen.queryByRole('columnheader', { name: '各策略在下跌中的贡献' })).toBeNull()
  })

  it('says when the sleeve book moved further than the equity did', () => {
    render(
      <DrawdownEpisodesTable
        episodes={[{ ...episode, sleeve_contributions: { trend: -0.1 }, sleeve_blend: -0.1 }]}
      />,
    )

    expect(
      screen.getByText(/资金曲线跌了 8.12%,各策略加起来是 -10.00%/),
    ).toBeTruthy()
  })
})
