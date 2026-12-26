import { describe, expect, it } from 'vitest'
import { metricLabelZh, metricSectionZh, metricValueZh } from './metric-label-zh'

describe('metricLabelZh', () => {
  it('names a reading in Chinese', () => {
    expect(metricLabelZh('Total Return')).toBe('累计收益')
    expect(metricLabelZh('Max Drawdown')).toBe('最大回撤')
    // A name ending in an apostrophe-s is listed as the surface states it.
    expect(metricLabelZh("OOS Shuffled Paths Drawing This Run's")).toBe(
      '样本外 打乱后回撤不小于本次的路径占比',
    )
  })

  it('names whose reading it is before the name, each prefix in its turn', () => {
    expect(metricLabelZh('OOS Sharpe')).toBe('样本外 夏普比率')
    expect(metricLabelZh('Benchmark Max Drawdown')).toBe('基准 最大回撤')
    expect(metricLabelZh('OOS Benchmark Positive 3M Windows')).toBe('样本外 基准 近 3 月窗口赚钱占比')
  })

  it('reads the out-of-sample return and the deflated Sharpe in the page words', () => {
    expect(metricLabelZh('OOS Return')).toBe('样本外 收益')
    // The card states a probability; its name says so, since the number beside it is a Sharpe ratio.
    expect(metricLabelZh('DSR Probability')).toBe('成绩高过运气的把握(DSR)')
    expect(metricLabelZh('Deflated Sharpe (DSR)')).toBe('Deflated Sharpe (DSR)')
  })

  it('shows a label this build does not list as it was stated', () => {
    expect(metricLabelZh('WF Efficiency · 3 of 4 folds')).toBe('WF Efficiency · 3 of 4 folds')
    expect(metricLabelZh('OOS Something New')).toBe('OOS Something New')
  })
})

describe('metricValueZh', () => {
  it('restates a count in Chinese', () => {
    expect(metricValueZh('61.1% of 180')).toBe('61.1% / 180')
    expect(metricValueZh('269 of 504 bars')).toBe('269 / 504 根')
    expect(metricValueZh('41 bars')).toBe('41 根')
    expect(metricValueZh('38 bars (12 open at the end)')).toBe('38 根(期末仍有 12 根未修复)')
    expect(metricValueZh('481 needed, 285 run')).toBe('需要 481 根,已跑 285 根')
  })

  it('shows a number, a ratio and a dated reading as stated', () => {
    expect(metricValueZh('+12.30%')).toBe('+12.30%')
    expect(metricValueZh('1.40x')).toBe('1.40x')
    expect(metricValueZh('+6.10% (2024-03-28)')).toBe('+6.10% (2024-03-28)')
    expect(metricValueZh('-0.40 – 1.20')).toBe('-0.40 – 1.20')
    expect(metricValueZh('—')).toBe('—')
  })
})

describe('metricSectionZh', () => {
  it('names the sections a surface deals its cards into', () => {
    expect(metricSectionZh('Returns')).toBe('收益')
    expect(metricSectionZh('OOS vs Benchmark')).toBe('样本外相对基准')
    expect(metricSectionZh('Sharpe Confidence')).toBe('夏普比率的把握')
    expect(metricSectionZh('vs ^GSPC')).toBe('相对 ^GSPC')
    expect(metricSectionZh('^GSPC Fall')).toBe('^GSPC 的回撤')
    expect(metricSectionZh('Out-of-Sample Performance')).toBe('样本外表现')
  })

  it('shows an unlisted title as it was stated', () => {
    expect(metricSectionZh('Deepest Drawdowns · A Table')).toBe('Deepest Drawdowns · A Table')
  })
})
