import { describe, expect, it } from 'vitest'

import { DRAWDOWN_EPISODES_MAX, readDrawdownEpisodes } from './drawdown-episodes'

const recovered = {
  peak_date: '2024-03-20',
  trough_date: '2024-04-15',
  recovery_date: '2024-06-03',
  depth: 0.0812,
  bars_to_trough: 18,
  bars_to_recover: 52,
}

describe('readDrawdownEpisodes', () => {
  it('reads a recovered and an open episode as the result states them', () => {
    const open = { ...recovered, recovery_date: null, depth: 0.035, bars_to_recover: null }
    expect(readDrawdownEpisodes([recovered, open])).toEqual([recovered, open])
  })

  it('lists at most the cap and keeps the order of the result', () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ ...recovered, depth: 0.01 * (8 - i) }))
    const episodes = readDrawdownEpisodes(many)

    expect(episodes).toHaveLength(DRAWDOWN_EPISODES_MAX)
    expect(episodes?.[0].depth).toBe(0.08)
    expect(episodes?.at(-1)?.depth).toBe(0.04)
  })

  it('drops a row that cannot be read and states nothing when none is left', () => {
    expect(readDrawdownEpisodes([recovered, { depth: 1.5 }, null])).toEqual([recovered])
    expect(readDrawdownEpisodes([{ depth: 'x' }])).toBeNull()
    expect(readDrawdownEpisodes([{ ...recovered, depth: 1.5 }])).toBeNull()
    expect(readDrawdownEpisodes([])).toBeNull()
    expect(readDrawdownEpisodes(undefined)).toBeNull()
  })

  it('reads no recovery length for an episode that has not recovered', () => {
    expect(
      readDrawdownEpisodes([{ ...recovered, recovery_date: null, bars_to_recover: 52 }])?.[0]
        .bars_to_recover,
    ).toBeNull()
  })
})
