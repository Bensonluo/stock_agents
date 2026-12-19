import { describe, expect, it } from 'vitest'
import { actionZh, dominantZh, readingZh, recommendationZh, signalZh, strengthZh, trendKeyZh } from './key-vocabulary'

describe('key vocabulary', () => {
  it('names a trend key in full, keeping 强势 apart from the plain reading', () => {
    expect(trendKeyZh('strong_bearish')).toBe('强势看跌')
    expect(trendKeyZh('neutral')).toBe('中性')
    expect(trendKeyZh('sideways')).toBe('sideways')
  })

  it('names the recommendation keys and the labels a provider states', () => {
    expect(recommendationZh('buy')).toBe('买入')
    expect(recommendationZh('outperform')).toBe('跑赢大盘')
    expect(recommendationZh('overweight')).toBe('增持')
  })

  it('keeps a label already in Chinese', () => {
    expect(dominantZh('买入')).toBe('买入')
    expect(dominantZh('buy')).toBe('买入')
  })

  it('names each technical signal and the trend strength', () => {
    expect(signalZh('overbought')).toBe('超买')
    expect(signalZh('oversold')).toBe('超卖')
    expect(signalZh('above_average')).toBe('高于常态')
    expect(signalZh('high')).toBe('放量')
    expect(signalZh('low')).toBe('缩量')
    expect(strengthZh('developing')).toBe('正在走强')
    expect(strengthZh('very_strong')).toBe('走势很强')
  })
  it('reads an action and a mixed key column through the same tables', () => {
    expect(actionZh('buy')).toBe('买入')
    expect(actionZh('reduce')).toBe('减仓')
    expect(actionZh('STRONG_SELL')).toBe('强烈卖出')
    expect(actionZh('')).toBe('持有')
    expect(actionZh('hold_more')).toBe('hold_more')
    expect(readingZh('strong_bullish')).toBe('强势看涨')
    expect(readingZh('overbought')).toBe('超买')
    expect(readingZh('bearish')).toBe('看跌')
    expect(readingZh('good')).toBe('良好')
    expect(readingZh('hold')).toBe('持有')
    expect(readingZh('reduce')).toBe('减持')
    expect(readingZh('bull_market')).toBe('看涨')
    expect(readingZh('sideways')).toBe('中性')
    expect(readingZh('')).toBe('中性')
  })

})
