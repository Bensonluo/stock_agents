import { describe, it, expect } from 'vitest'
import { formatElapsed, readRunProgress } from './run-progress'

const base = { iteration: 2, maxIterations: 15, status: 'processing' as const }

describe('readRunProgress', () => {
  it('counts the rounds as a count and follows the clock for the bar', () => {
    const reading = readRunProgress({ ...base, elapsedMs: 37_000 })
    expect(reading.rounds).toBe('第 2 轮 · 最多 15 轮')
    expect(reading.elapsed).toBe('已运行 37 秒')
    expect(reading.bar).toBe(31)
    expect(reading.expectation).toBe('通常 1 到 2 分钟')
  })

  it('reads the bar the same wherever in its rounds a run is', () => {
    const early = readRunProgress({ ...base, iteration: 14, elapsedMs: 10_000 }).bar
    const late = readRunProgress({ ...base, iteration: 4, elapsedMs: 10_000 }).bar
    expect(early).toBe(late)
  })

  it('says a run is taking longer and holds the bar short of full', () => {
    const reading = readRunProgress({ ...base, elapsedMs: 400_000 })
    expect(reading.bar).toBe(95)
    expect(reading.expectation).toBe('比通常久，仍在运行')
  })

  it('fills the bar and states the time taken once the run has ended', () => {
    for (const status of ['completed', 'failed'] as const) {
      const reading = readRunProgress({ ...base, status, elapsedMs: 125_000 })
      expect(reading.bar).toBe(100)
      expect(reading.elapsed).toBe('用时 2 分 5 秒')
      expect(reading.expectation).toBeNull()
    }
  })

  it('states the usual time and an empty bar when the clock is unavailable', () => {
    const reading = readRunProgress({ ...base, elapsedMs: null })
    expect(reading.elapsed).toBe('计时不可用')
    expect(reading.bar).toBe(0)
    expect(reading.expectation).toBe('通常 1 到 2 分钟')
  })

  it('states no rounds when the run states no cap', () => {
    expect(readRunProgress({ ...base, maxIterations: 0, elapsedMs: 1000 }).rounds).toBeNull()
  })
})

describe('formatElapsed', () => {
  it('reads seconds and minutes', () => {
    expect(formatElapsed(0)).toBe('0 秒')
    expect(formatElapsed(65_000)).toBe('1 分 5 秒')
  })
})
