import { describe, expect, it } from 'vitest'
import { rebalanceNeighboursTitle, rebalanceNeighboursVerdict, readRebalanceNeighbours } from './rebalance-neighbours'

const reading = {
  run: 'weekly',
  rows: [
    { rebalance_freq: 'weekly', sharpe: 1.1, total_return: 0.118 },
    { rebalance_freq: 'daily', sharpe: 0.85, total_return: 0.1006 },
    { rebalance_freq: 'biweekly', sharpe: 1.01, total_return: 0.1011 },
    { rebalance_freq: 'monthly', sharpe: 1.22, total_return: 0.1273 },
  ],
}

describe('readRebalanceNeighbours', () => {
  it('reads the run and its rows', () => {
    expect(readRebalanceNeighbours({ rebalance_neighbours: reading })).toEqual({
      run: 'weekly',
      rows: [
        { frequency: 'weekly', sharpe: 1.1, totalReturn: 0.118 },
        { frequency: 'daily', sharpe: 0.85, totalReturn: 0.1006 },
        { frequency: 'biweekly', sharpe: 1.01, totalReturn: 0.1011 },
        { frequency: 'monthly', sharpe: 1.22, totalReturn: 0.1273 },
      ],
    })
  })

  it('reads nothing from a result that states none', () => {
    expect(readRebalanceNeighbours({ metrics: {} })).toBeNull()
    expect(readRebalanceNeighbours(null)).toBeNull()
    expect(readRebalanceNeighbours({ rebalance_neighbours: null })).toBeNull()
  })

  it('reads nothing when the run itself has no readable row', () => {
    const rows = reading.rows.filter((row) => row.rebalance_freq !== 'weekly')
    expect(readRebalanceNeighbours({ rebalance_neighbours: { ...reading, rows } })).toBeNull()
    expect(readRebalanceNeighbours({ rebalance_neighbours: { run: 'hourly', rows } })).toBeNull()
  })

  it('leaves out a row whose numbers do not read', () => {
    const rows = [...reading.rows, { rebalance_freq: 'monthly', sharpe: null, total_return: 0.1 }]
    const out = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, rows: [...rows.slice(0, 1), rows[4]] } })
    expect(out?.rows).toEqual([{ frequency: 'weekly', sharpe: 1.1, totalReturn: 0.118 }])
  })
})

describe('the note text', () => {
  it('names the run and where its Sharpe sits between the others', () => {
    const out = readRebalanceNeighbours({ rebalance_neighbours: reading })!
    expect(rebalanceNeighboursTitle(out)).toBe(
      'Rebalance Neighbours · this run at Weekly, read beside the others'
    )
    expect(rebalanceNeighboursVerdict(out)).toBe(
      "Sharpe ranges from 0.85 (daily) to 1.22 (monthly). This run's 1.10 sits between them."
    )
  })

  it('says when the run is an end of the range, either way', () => {
    const high = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, run: 'monthly' } })!
    const low = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, run: 'daily' } })!
    expect(rebalanceNeighboursVerdict(high)).toBe(
      "Sharpe ranges from 0.85 (daily) to 1.22 (monthly). This run's 1.22 is the high end of it."
    )
    expect(rebalanceNeighboursVerdict(low)).toBe(
      "Sharpe ranges from 0.85 (daily) to 1.22 (monthly). This run's 0.85 is the low end of it."
    )
  })

  it('says when the run is the only frequency that read', () => {
    const alone = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, rows: reading.rows.slice(0, 1) } })!
    expect(rebalanceNeighboursVerdict(alone)).toBe('This is the only frequency that read.')
  })
})
