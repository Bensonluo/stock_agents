// Regression pins for the statistical verdict tiers. These functions decide
// when a measurement-chain result is labeled 显著 / 帮倒忙 / 与噪音不可区分 —
// a flipped tier mislabels statistical evidence. Extracted verbatim from
// BacktestForm (null benchmark), WalkForwardForm (DSR), CalibrationForm
// (Wilson floor) and the monitoring page (provider health) in iteration 126;
// the pins lock CURRENT behavior, boundaries included.
import { describe, it, expect } from 'vitest'
import {
  nullBenchmarkVerdict,
  deflatedSharpeVerdict,
  calibrationVerdict,
  providerTone,
  providerStatusZh,
  providerErrorZh,
  preferredTStat,
  tStatTier,
  tStatVerdict,
  calibrationGapTier,
  T_STAT_CLS,
  CALIBRATION_GAP_CLS,
} from '@/lib/verdicts'

const EMERALD = 'text-emerald-600 dark:text-emerald-400'
const RED = 'text-red-500'
const AMBER = 'text-amber-700 dark:text-amber-400'

describe('nullBenchmarkVerdict', () => {
  it('labels p ≤ 0.05 as significantly better than random (boundary inclusive)', () => {
    expect(nullBenchmarkVerdict(0.05)).toEqual({
      text: '信号显著优于随机入场（p ≤ 0.05）',
      cls: EMERALD,
    })
    expect(nullBenchmarkVerdict(0.01).cls).toBe(EMERALD)
  })
  it('labels p ≥ 0.95 as an anti-signal — timing hurts (boundary inclusive)', () => {
    expect(nullBenchmarkVerdict(0.95).cls).toBe(RED)
    expect(nullBenchmarkVerdict(0.99).cls).toBe(RED)
  })
  it('keeps the middle band honest — indistinguishable from random timing', () => {
    expect(nullBenchmarkVerdict(0.5).cls).toBe(AMBER)
    expect(nullBenchmarkVerdict(0.94).cls).toBe(AMBER)
    expect(nullBenchmarkVerdict(0.06).cls).toBe(AMBER)
  })
})

describe('deflatedSharpeVerdict', () => {
  it('labels DSR ≥ 0.95 as surviving the selection-bias discount (boundary inclusive)', () => {
    expect(deflatedSharpeVerdict(0.95).cls).toBe(EMERALD)
    expect(deflatedSharpeVerdict(0.99).cls).toBe(EMERALD)
  })
  it('labels DSR ≤ 0.05 as a search survivor (boundary inclusive)', () => {
    expect(deflatedSharpeVerdict(0.05).cls).toBe(RED)
    expect(deflatedSharpeVerdict(0.01).cls).toBe(RED)
  })
  it('keeps the middle band honest — cannot beat selection noise yet', () => {
    expect(deflatedSharpeVerdict(0.5).cls).toBe(AMBER)
    expect(deflatedSharpeVerdict(0.949).cls).toBe(AMBER)
    expect(deflatedSharpeVerdict(0.06).cls).toBe(AMBER)
  })
})

describe('calibrationVerdict', () => {
  it('reports 无成熟事件 when hit_rate is null', () => {
    expect(calibrationVerdict(null, null)).toEqual({ text: '无成熟事件', cls: AMBER })
    expect(calibrationVerdict(null, 0.7).text).toBe('无成熟事件')
  })
  it('confirms the edge only when the Wilson lower bound is strictly above 0.5', () => {
    expect(calibrationVerdict(0.7, 0.55).cls).toBe(EMERALD)
    // Exactly 0.5 is NOT > 0.5 — the strict comparison is the whole point of
    // a conservative floor: a boundary-bound estimate stays inconclusive.
    expect(calibrationVerdict(0.7, 0.5).cls).toBe(AMBER)
  })
  it('labels sub-half hit rates red even before Wilson is considered', () => {
    expect(calibrationVerdict(0.45, 0.3).cls).toBe(RED)
  })
  it('keeps hit ≥ 0.5 without a confirming bound amber — sample not yet conclusive', () => {
    expect(calibrationVerdict(0.6, null).cls).toBe(AMBER)
    expect(calibrationVerdict(0.5, 0.4).cls).toBe(AMBER)
  })
})

describe('providerTone', () => {
  it('is healthy whenever fail === 0 (vacuously healthy with no outcomes)', () => {
    expect(providerTone({ ok: 3, fallback: 1, fail: 0 })).toBe('healthy')
    expect(providerTone({ ok: 0, fallback: 0, fail: 0 })).toBe('healthy')
  })
  it('is down only when every recorded outcome failed', () => {
    expect(providerTone({ ok: 0, fallback: 0, fail: 5 })).toBe('down')
  })
  it('is degraded when failures coexist with any surviving outcome', () => {
    expect(providerTone({ ok: 2, fallback: 0, fail: 1 })).toBe('degraded')
    // fallback counts as survival — the fallback chain caught the failures.
    expect(providerTone({ ok: 0, fallback: 2, fail: 3 })).toBe('degraded')
  })
})

describe('providerStatusZh', () => {
  it('names the state of a source in words', () => {
    expect(providerStatusZh({ ok: 3, fallback: 0, fail: 0 })).toBe('正常')
    expect(providerStatusZh({ ok: 2, fallback: 0, fail: 1 })).toBe('部分失败')
    expect(providerStatusZh({ ok: 0, fallback: 0, fail: 5 })).toBe('不可用')
  })
  it('does not call a source nothing has used healthy', () => {
    expect(providerStatusZh({ ok: 0, fallback: 0, fail: 0 })).toBe('尚未调用')
  })
})

describe('preferredTStat', () => {
  it('prefers the Newey-West t whenever it is a number', () => {
    expect(preferredTStat(0.31, 2.5)).toBe(0.31)
  })
  it('falls back to the raw t when NW is absent', () => {
    expect(preferredTStat(null, 2.5)).toBe(2.5)
    expect(preferredTStat(undefined, 2.5)).toBe(2.5)
  })
  it('returns null when neither is a number', () => {
    expect(preferredTStat(null, null)).toBeNull()
    expect(preferredTStat(undefined, undefined)).toBeNull()
  })
})

describe('tStatTier', () => {
  it('labels |t| ≥ 2 signal/anti with inclusive boundaries', () => {
    expect(tStatTier(2)).toBe('signal')
    expect(tStatTier(2.5)).toBe('signal')
    expect(tStatTier(-2)).toBe('anti')
    expect(tStatTier(-2.5)).toBe('anti')
  })
  it('keeps the ±2 interior inconclusive', () => {
    expect(tStatTier(1.9)).toBe('inconclusive')
    expect(tStatTier(-1.9)).toBe('inconclusive')
    expect(tStatTier(0)).toBe('inconclusive')
  })
  it('treats absent t as inconclusive, not zero evidence', () => {
    expect(tStatTier(null)).toBe('inconclusive')
    expect(tStatTier(undefined)).toBe('inconclusive')
  })
})

describe('tStatVerdict', () => {
  it('renders the headline IC verdicts with the shared colors', () => {
    expect(tStatVerdict(2.1)).toEqual({
      text: '决策分数的相对排序显著预测了前向收益（t ≥ 2）',
      cls: EMERALD,
    })
    expect(tStatVerdict(-2.1).cls).toBe(RED)
    expect(tStatVerdict(1).cls).toBe(AMBER)
  })
})

describe('calibrationGapTier', () => {
  it('labels gap ≥ +5pp as systematic overconfidence (boundary inclusive)', () => {
    expect(calibrationGapTier(0.05)).toBe('overconfident')
    expect(calibrationGapTier(0.06)).toBe('overconfident')
  })
  it('labels gap ≤ -5pp as systematic conservatism (boundary inclusive)', () => {
    expect(calibrationGapTier(-0.05)).toBe('conservative')
    expect(calibrationGapTier(-0.06)).toBe('conservative')
  })
  it('keeps sub-5pp gaps aligned', () => {
    expect(calibrationGapTier(0.049)).toBe('aligned')
    expect(calibrationGapTier(0)).toBe('aligned')
    expect(calibrationGapTier(-0.049)).toBe('aligned')
  })
})

describe('tier color maps', () => {
  it('maps t-stat tiers to the shared verdict colors', () => {
    expect(T_STAT_CLS.signal).toBe(EMERALD)
    expect(T_STAT_CLS.anti).toBe(RED)
    // Inconclusive carries no color — the surrounding context decides.
    expect(T_STAT_CLS.inconclusive).toBe('')
  })
  it('maps calibration gaps: overconfident amber / conservative blue / aligned emerald', () => {
    expect(CALIBRATION_GAP_CLS.overconfident).toBe(AMBER)
    expect(CALIBRATION_GAP_CLS.conservative).toBe('text-blue-500')
    expect(CALIBRATION_GAP_CLS.aligned).toBe(EMERALD)
  })
})

describe('providerErrorZh', () => {
  it('names the cause of a provider failure in the reader\'s words', () => {
    expect(providerErrorZh('YFRateLimitError: Too Many Requests. Rate limited. Try after a while.')).toBe('请求过于频繁，被数据源限流')
    expect(providerErrorZh('HTTP 429')).toBe('请求过于频繁，被数据源限流')
    expect(providerErrorZh('ReadTimeout: read operation timed out')).toBe('数据源响应超时')
    expect(providerErrorZh('ConnectionError: connection reset by peer')).toBe('连不上数据源')
    expect(providerErrorZh('HTTP 503 Service Unavailable')).toBe('数据源服务出错')
    expect(providerErrorZh('no dates')).toBe('数据源没有返回数据')
    expect(providerErrorZh('coverage gate: 100 bars cannot cover 3y')).toBe('返回的行情不够请求的日期区间')
  })
  it('keeps a text it cannot read, so the row never states a cause it was not told', () => {
    expect(providerErrorZh('something unusual')).toBe('something unusual')
  })
})
