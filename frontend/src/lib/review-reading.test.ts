import { describe, expect, it } from 'vitest'
import { readingCondition, readingPhrase, readingValue, readingWindow } from './review-reading'

describe('review readings', () => {
  it('formats ratios, differences and amounts without guessing unknown units', () => {
    expect(readingValue('0.284', 'ratio')).toBe('28.4%')
    expect(readingValue('-0.016', 'ratio', true)).toBe('-1.6 个百分点')
    expect(readingValue('1234567.5', 'CNY')).toBe('1,234,567.5')
    expect(readingValue('0.284', undefined)).toBe('0.284')
    expect(readingValue('not a number', 'ratio')).toBe('not a number')
  })
  it('reads each comparison and preserves unknown conditions', () => {
    for (const [operator, label] of [['>=', '不低于'], ['>', '高于'], ['<=', '不高于'], ['<', '低于'], ['==', '等于']]) {
      expect(readingCondition({ rule_version: { metric: 'gross_margin', operator, threshold: '0.3', unit: 'ratio', target_period: '2026Q3' } })).toBe(`单季毛利率 ${label} 30.0% · 报告期 2026Q3`)
    }
    expect(readingCondition({ benchmark: { operator: '!=', threshold: 1 } })).toBeNull()
  })
  it('reads inclusive dates and leaves invalid or unfamiliar windows as stated', () => {
    expect(readingWindow({ start: '2026-04-01', end: '2026-06-30' })).toBe('2026-04-01 至 2026-06-30（91 天）')
    expect(readingWindow({ start: '2026-06-30', end: '2026-06-30' })).toBe('2026-06-30 至 2026-06-30（1 天）')
    expect(readingWindow({ start: '2026-02-30', end: '2026-03-01' })).toBe('{"start":"2026-02-30","end":"2026-03-01"}')
    expect(readingWindow('2026Q3')).toBe('2026Q3')
    expect(readingWindow({ horizon_bars: 20 })).toBe('未来 20 个交易日（按日线 bar 计）')
    expect(readingWindow({ horizon_bars: 0 })).toBe('{"horizon_bars":0}')
    expect(readingWindow({ horizon_bars: 20, start: '2026-04-01', end: '2026-06-30' })).toBe('2026-04-01 至 2026-06-30（91 天）')
  })
  it('translates known phrases and retains unknown ones', () => {
    expect(readingPhrase(['in_sample', 'unfamiliar'])).toBe('样本内；unfamiliar')
    expect(readingPhrase({ score: 1 })).toBe('{"score":1}')
  })
})
