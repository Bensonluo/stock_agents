import { describe, expect, it } from 'vitest'
import { readBenchmarkReading } from './benchmark-reading'

describe('readBenchmarkReading', () => {
  it('reads what the route states about the run against its benchmark', () => {
    expect(
      readBenchmarkReading({
        symbol: '^GSPC',
        unavailable: false,
        total_return: 0.2,
        excess: -0.05,
        beta: 1.1,
        alpha_annualized: -0.02,
        upside_capture: 0.9,
        downside_capture: 1.2,
        tracking_error: 0.14,
        information_ratio: -0.3,
        capture_ratio: 0.75,
        batting_average: 0.46,
        benchmark_correlation: 0.8,
        benchmark_r_squared: 0.64,
        benchmark_max_drawdown: 0.15,
        drawdown_reduction: -0.02,
      }),
    ).toEqual({
      symbol: '^GSPC',
      unavailable: false,
      totalReturn: 0.2,
      excess: -0.05,
      beta: 1.1,
      alpha: -0.02,
      upsideCapture: 0.9,
      downsideCapture: 1.2,
      trackingError: 0.14,
      informationRatio: -0.3,
      captureRatio: 0.75,
      battingAverage: 0.46,
      correlation: 0.8,
      rSquared: 0.64,
      benchmarkMaxDrawdown: 0.15,
      drawdownReduction: -0.02,
    })
  })

  it('keeps a reading the run could not state as null', () => {
    const reading = readBenchmarkReading({ symbol: 'SPY', unavailable: false, total_return: 0.1 })
    expect(reading).toEqual({
      symbol: 'SPY',
      unavailable: false,
      totalReturn: 0.1,
      excess: null,
      beta: null,
      alpha: null,
      upsideCapture: null,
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
  })

  it('states a benchmark whose data did not arrive', () => {
    expect(readBenchmarkReading({ symbol: '^GSPC', unavailable: true })).toEqual({
      symbol: '^GSPC',
      unavailable: true,
      totalReturn: null,
      excess: null,
      beta: null,
      alpha: null,
      upsideCapture: null,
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
  })

  it('returns null when the request named no benchmark', () => {
    expect(readBenchmarkReading(undefined)).toBeNull()
    expect(readBenchmarkReading(null)).toBeNull()
    expect(readBenchmarkReading({})).toBeNull()
  })
})
