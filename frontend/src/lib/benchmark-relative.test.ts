import { describe, expect, it } from 'vitest'

import { captureReading, readBenchmarkRelative } from './benchmark-relative'

describe('benchmark relative readings', () => {
  it('reads the four readings a result states', () => {
    expect(
      readBenchmarkRelative({
        beta: 1.12,
        alpha_annualized: 0.031,
        upside_capture: 0.86,
        downside_capture: 0.62,
        tracking_error: 0.0412,
        information_ratio: 0.75,
      }),
    ).toEqual({
      beta: 1.12,
      alpha: 0.031,
      upsideCapture: 0.86,
      downsideCapture: 0.62,
      trackingError: 0.0412,
      informationRatio: 0.75,
    })
  })

  it('keeps a reading the result leaves out as null beside the ones it states', () => {
    expect(readBenchmarkRelative({ beta: null, upside_capture: 0.9 })).toEqual({
      beta: null,
      alpha: null,
      upsideCapture: 0.9,
      downsideCapture: null,
      trackingError: null,
      informationRatio: null,
    })
    expect(readBenchmarkRelative({ information_ratio: 1.2 })).toEqual({
      beta: null,
      alpha: null,
      upsideCapture: null,
      downsideCapture: null,
      trackingError: null,
      informationRatio: 1.2,
    })
  })

  it('states nothing when the result states none of them', () => {
    expect(readBenchmarkRelative({})).toBeNull()
    expect(readBenchmarkRelative({ beta: Number.NaN, upside_capture: Number.NaN })).toBeNull()
    expect(readBenchmarkRelative({ beta: null, alpha_annualized: null })).toBeNull()
  })

  it('states a capture as a multiple', () => {
    expect(captureReading(0.624)).toBe('0.62x')
    expect(captureReading(-0.2)).toBe('-0.20x')
    expect(captureReading(null)).toBe('—')
  })
})
