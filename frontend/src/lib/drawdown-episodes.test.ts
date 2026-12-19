import { describe, expect, it } from 'vitest'

import {
  DRAWDOWN_EPISODES_MAX,
  DRAWDOWN_SLEEVES_MAX,
  readDrawdownEpisodes,
  sleeveBlendGap,
} from './drawdown-episodes'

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
    expect(readDrawdownEpisodes([recovered, open])).toEqual([
      { ...recovered, sleeve_contributions: null, sleeve_blend: null },
      { ...open, sleeve_contributions: null, sleeve_blend: null },
    ])
  })

  it('lists at most the cap and keeps the order of the result', () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ ...recovered, depth: 0.01 * (8 - i) }))
    const episodes = readDrawdownEpisodes(many)

    expect(episodes).toHaveLength(DRAWDOWN_EPISODES_MAX)
    expect(episodes?.[0].depth).toBe(0.08)
    expect(episodes?.at(-1)?.depth).toBe(0.04)
  })

  it('drops a row that cannot be read and states nothing when none is left', () => {
    expect(readDrawdownEpisodes([recovered, { depth: 1.5 }, null])).toEqual([
      { ...recovered, sleeve_contributions: null, sleeve_blend: null },
    ])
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

describe('sleeve contributions', () => {
  it('reads what each sleeve added over the fall, largest loss first, at most the cap', () => {
    const raw = {
      ...recovered,
      sleeve_contributions: { trend: -0.031, momentum: 0.004, value: -0.0122, 'x y': -0.2 },
    }
    const episode = readDrawdownEpisodes([raw])?.[0]

    expect(episode?.sleeve_contributions).toEqual([
      ['x y', -0.2],
      ['trend', -0.031],
      ['value', -0.0122],
      ['momentum', 0.004],
    ])
  })

  it('keeps at most the cap, the sleeves that moved the equity most', () => {
    const raw = {
      ...recovered,
      sleeve_contributions: Object.fromEntries(
        Array.from({ length: 10 }, (_, i) => [`s${i}`, (i - 5) / 100]),
      ),
    }
    const read = readDrawdownEpisodes([raw])?.[0].sleeve_contributions ?? []

    expect(read).toHaveLength(DRAWDOWN_SLEEVES_MAX)
    expect(read.map(([name]) => name).sort()).toEqual(['s0', 's1', 's2', 's3', 's8', 's9'])
  })

  it('drops entries that are not finite numbers and states none when none is left', () => {
    const raw = {
      ...recovered,
      sleeve_contributions: { a: 'x', b: Number.NaN, c: null, d: Number.POSITIVE_INFINITY },
    }

    expect(readDrawdownEpisodes([raw])?.[0].sleeve_contributions).toBeNull()
  })
})

describe('sleeve blend note', () => {
  it('names the widest gap between the sleeve book and the equity when they disagree', () => {
    const far = {
      ...recovered,
      sleeve_contributions: { trend: -0.1 },
      sleeve_blend: -0.1,
    }
    const near = {
      ...recovered,
      sleeve_contributions: { trend: -0.075 },
      sleeve_blend: -0.075,
    }
    const read = readDrawdownEpisodes([far, near])
    if (!read) throw new Error('the episodes did not read')

    expect(sleeveBlendGap(read)).toEqual({ blend: -0.1, depth: 0.0812 })
  })

  it('states nothing when every episode agrees within a fifth of its depth', () => {
    const read = readDrawdownEpisodes([
      { ...recovered, sleeve_contributions: { trend: -0.07 }, sleeve_blend: -0.07 },
    ])

    expect(read && sleeveBlendGap(read)).toBeNull()
  })
})
