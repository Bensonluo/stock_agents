import { describe, expect, it } from 'vitest'
import { shapeCards, sharpeConfidenceCards, tailRiskCards, tailRatioCard } from './sharpeConfidence'

const reading = { sharpe_band: { samples: 1000, p5: -0.18, median: 1.1, p95: 2.8 }, stability: 0.88, sharpe_above_zero_prob: 0.9, skew: -0.4231, kurtosis: 2.15 }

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
      { label: 'Skew', value: '-0.42' },
      { label: 'Kurtosis (excess)', value: '2.15' },
    ])
  })

  it('prefixes each card and reads a dash for a reading the run cannot state', () => {
    expect(sharpeConfidenceCards({ sharpe_band: null, stability: null }, 'OOS ')).toEqual([
      { label: 'OOS Prob. Sharpe > 0', value: '—' },
      { label: 'OOS Stability', value: '—' },
      { label: 'OOS Skew', value: '—' },
      { label: 'OOS Kurtosis (excess)', value: '—' },
    ])
  })
})

describe('tailRatioCard', () => {
  it('reads the ratio with its x suffix, and a dash when the run stated none', () => {
    expect(tailRatioCard(1.37)).toEqual({ label: 'Tail Ratio 95/5', value: '1.37x' })
    expect(tailRatioCard(null, 'OOS ')).toEqual({ label: 'OOS Tail Ratio 95/5', value: '—' })
  })
})

describe('tailRiskCards', () => {
  it('states the daily VaR and the expected shortfall beside each other', () => {
    expect(
      tailRiskCards({ var_95_daily: -0.006, cvar_95_daily: -0.011 }, 'OOS '),
    ).toEqual([
      { label: 'OOS VaR 95% (Daily)', value: '-0.60%' },
      { label: 'OOS CVaR 95% (Daily)', value: '-1.10%' },
    ])
  })

  it('reads a dash for a reading the run cannot state', () => {
    expect(tailRiskCards({ var_95_daily: null, cvar_95_daily: -0.011 })).toEqual([
      { label: 'VaR 95% (Daily)', value: '—' },
      { label: 'CVaR 95% (Daily)', value: '-1.10%' },
    ])
  })
})

describe('shapeCards', () => {
  it('states the skew and the excess kurtosis a record carries, a dash when it states none', () => {
    expect(shapeCards({ skew: 0.5, kurtosis: -1.204 }, 'OOS ')).toEqual([
      { label: 'OOS Skew', value: '0.50' },
      { label: 'OOS Kurtosis (excess)', value: '-1.20' },
    ])
    expect(shapeCards({})).toEqual([
      { label: 'Skew', value: '—' },
      { label: 'Kurtosis (excess)', value: '—' },
    ])
  })
})
