import { describe, expect, it } from 'vitest'
import { sharpeConfidenceCards, tailRatioCard } from './sharpeConfidence'

const reading = { sharpe_band: { samples: 1000, p5: -0.18, median: 1.1, p95: 2.8 }, stability: 0.88, sharpe_above_zero_prob: 0.9 }

describe('sharpeConfidenceCards', () => {
  it('states nothing when the run stated no reading', () => {
    expect(sharpeConfidenceCards(null)).toEqual([])
    expect(sharpeConfidenceCards(undefined)).toEqual([])
    expect(sharpeConfidenceCards('x')).toEqual([])
  })

  it('states the band, the probability and the stability of the run', () => {
    expect(sharpeConfidenceCards(reading)).toEqual([
      { label: 'Sharpe 95% Band', value: '-0.18 – 2.80' },
      { label: 'Prob. Sharpe > 0', value: '90.0%' },
      { label: 'Stability', value: '0.88' },
    ])
  })

  it('prefixes each card and reads a dash for a reading the run cannot state', () => {
    expect(sharpeConfidenceCards({ sharpe_band: null, stability: null }, 'OOS ')).toEqual([
      { label: 'OOS Prob. Sharpe > 0', value: '—' },
      { label: 'OOS Stability', value: '—' },
    ])
  })
})

describe('tailRatioCard', () => {
  it('reads the ratio with its x suffix, and a dash when the run stated none', () => {
    expect(tailRatioCard(1.37)).toEqual({ label: 'Tail Ratio 95/5', value: '1.37x' })
    expect(tailRatioCard(null, 'OOS ')).toEqual({ label: 'OOS Tail Ratio 95/5', value: '—' })
  })
})
