import { describe, expect, it } from 'vitest'
import { sharpeBandCard } from './sharpeBand'

describe('sharpeBandCard', () => {
  it('states nothing when the run stated no band', () => {
    expect(sharpeBandCard(null)).toEqual([])
    expect(sharpeBandCard({})).toEqual([])
    expect(sharpeBandCard({ samples: 1000 })).toEqual([])
  })

  it('states the band the run drew its Sharpes over', () => {
    expect(sharpeBandCard({ samples: 1000, p5: 1.2, median: 1.6, p95: 1.85 })).toEqual([
      { label: 'Sharpe 95% Band', value: '1.20 – 1.85' },
    ])
    expect(sharpeBandCard({ samples: 980, p5: -0.3, median: 0.1, p95: 0.5 }, 'OOS ')).toEqual([
      { label: 'OOS Sharpe 95% Band', value: '-0.30 – 0.50' },
    ])
  })
})
