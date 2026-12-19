import { describe, expect, it } from 'vitest'
import { drawdownReadingCards } from './drawdownReadings'

describe('drawdownReadingCards', () => {
  it('states nothing when the curve stated no reading', () => {
    expect(drawdownReadingCards(null)).toEqual([])
    expect(drawdownReadingCards('x')).toEqual([])
  })

  it('states the stretch, the depth and what the curve earned against it', () => {
    expect(
      drawdownReadingCards({
        longest_underwater_bars: 76,
        ulcer_index: 0.0225,
        martin_ratio: 0.83,
        recovery_factor: 0.2345,
        gain_to_pain_ratio: 1.47,
      }),
    ).toEqual([
      { label: 'Longest Underwater', value: '76 bars' },
      { label: 'Ulcer Index', value: '2.25%' },
      { label: 'Martin', value: '0.83' },
      { label: 'Recovery Factor', value: '0.23' },
      { label: 'Gain-to-Pain (Monthly)', value: '1.47' },
    ])
  })

  it('prefixes each card and reads a dash for a reading the curve cannot state', () => {
    expect(drawdownReadingCards({ longest_underwater_bars: null, ulcer_index: 0.0312 }, 'OOS ')).toEqual([
      { label: 'OOS Longest Underwater', value: '—' },
      { label: 'OOS Ulcer Index', value: '3.12%' },
      { label: 'OOS Martin', value: '—' },
      { label: 'OOS Recovery Factor', value: '—' },
      { label: 'OOS Gain-to-Pain (Monthly)', value: '—' },
    ])
  })
})
