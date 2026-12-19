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
        capture_ratio: 1.39,
        batting_average: 0.52,
        benchmark_correlation: 0.84,
        benchmark_r_squared: 0.71,
        benchmark_max_drawdown: 0.182,
        drawdown_reduction: 0.034,
      }),
    ).toEqual({
      beta: 1.12,
      alpha: 0.031,
      upsideCapture: 0.86,
      downsideCapture: 0.62,
      trackingError: 0.0412,
      informationRatio: 0.75,
      captureRatio: 1.39,
      battingAverage: 0.52,
      correlation: 0.84,
      rSquared: 0.71,
      benchmarkMaxDrawdown: 0.182,
      drawdownReduction: 0.034,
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
      captureRatio: null,
      battingAverage: null,
      correlation: null,
      rSquared: null,
      benchmarkMaxDrawdown: null,
      drawdownReduction: null,
    })
    expect(readBenchmarkRelative({ information_ratio: 1.2 })).toEqual({
      beta: null,
      alpha: null,
      upsideCapture: null,
      downsideCapture: null,
      trackingError: null,
      informationRatio: 1.2,
      captureRatio: null,
      battingAverage: null,
      correlation: null,
      rSquared: null,
      benchmarkMaxDrawdown: null,
      drawdownReduction: null,
    })
  })

  it('states nothing when the result states none of them', () => {
    expect(readBenchmarkRelative({})).toBeNull()
    expect(readBenchmarkRelative({ beta: Number.NaN, upside_capture: Number.NaN })).toBeNull()
    expect(readBenchmarkRelative({ beta: null, alpha_annualized: null })).toBeNull()
    // A run with no capture to divide states the two as null and the rest as read.
    expect(readBenchmarkRelative({ capture_ratio: null, batting_average: 0.5 })).toMatchObject({
      captureRatio: null,
      battingAverage: 0.5,
    })
  })

  it('states a capture as a multiple', () => {
    expect(captureReading(0.624)).toBe('0.62x')
    expect(captureReading(-0.2)).toBe('-0.20x')
    expect(captureReading(null)).toBe('—')
  })
})
