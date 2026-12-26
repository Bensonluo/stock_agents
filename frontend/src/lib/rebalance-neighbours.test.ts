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
      '调仓频率对照 · 本次为每周'
    )
    expect(rebalanceNeighboursVerdict(out)).toBe(
      '夏普比率从 0.85（每日）到 1.22（每月）。本次的 1.10 落在两者之间。'
    )
  })

  it('says when the run is an end of the range, either way', () => {
    const high = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, run: 'monthly' } })!
    const low = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, run: 'daily' } })!
    expect(rebalanceNeighboursVerdict(high)).toBe(
      '夏普比率从 0.85（每日）到 1.22（每月）。本次的 1.22 是其中较高的。'
    )
    expect(rebalanceNeighboursVerdict(low)).toBe(
      '夏普比率从 0.85（每日）到 1.22（每月）。本次的 0.85 是其中较低的。'
    )
  })

  it('says when the run is the only frequency that read', () => {
    const alone = readRebalanceNeighbours({ rebalance_neighbours: { ...reading, rows: reading.rows.slice(0, 1) } })!
    expect(rebalanceNeighboursVerdict(alone)).toBe('只读出了这一个调仓频率。')
  })
})
