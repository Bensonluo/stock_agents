// 报告里以键出现的说法的中文读法：趋势、建议、动作、评级、技术信号。
// 键仍照原样走线(页面与引擎读它),这里只管给读者看的那一个词;
// 表里没有的键原样保留,已经是中文的标签不变。

export const trendKeyZh = (key: unknown): string => {
  const names: Record<string, string> = {
    strong_bullish: '强势看涨',
    bullish: '看涨',
    neutral: '中性',
    bearish: '看跌',
    strong_bearish: '强势看跌',
  }
  return typeof key === 'string' ? (names[key] ?? key) : ''
}

const RECOMMENDATION: Record<string, string> = {
  strong_buy: '强烈买入',
  buy: '买入',
  add: '加仓',
  hold: '持有',
  reduce: '减持',
  sell: '卖出',
  strong_sell: '强烈卖出',
  overweight: '增持',
  underweight: '减持',
  outperform: '跑赢大盘',
  underperform: '跑输大盘',
  market_perform: '与大盘相当',
}

export const recommendationZh = (key: unknown): string =>
  typeof key === 'string' ? (RECOMMENDATION[key.toLowerCase()] ?? key) : ''

// 委员会的动作。它和评级分开一张表:同一个 reduce,动作读「减仓」,评级读「减持」。
// 空动作表示未知，表里没有的键原样保留。
export const actionZh = (key: unknown): string => {
  const names: Record<string, string> = {
    strong_buy: '强烈买入',
    moderate_buy: '买入',
    buy: '买入',
    add: '加仓',
    hold: '持有',
    reduce: '减仓',
    sell: '卖出',
    strong_sell: '强烈卖出',
    moderate_sell: '卖出',
  }
  if (typeof key !== 'string' || key === '') return '暂无'
  return names[key.toLowerCase()] ?? key
}

// 一列可能混放几种键的取值(智能体报告的趋势、RSI、MACD 与整体评级共用一行读法):
// 先按趋势、评级、建议、信号四张表逐字读(基本面的整体评级线上传的是一个建议键,如 hold),
// 读不到再按字面里的 bull / bear / buy / sell 判方向,都不是就读中性。
export const readingZh = (key: unknown): string => {
  if (typeof key !== 'string' || key === '') return '中性'
  for (const read of [trendKeyZh, ratingZh, recommendationZh, signalZh]) {
    const exact = read(key)
    if (exact !== key) return exact
  }
  const lower = key.toLowerCase()
  if (lower.includes('bull') || lower.includes('buy')) return '看涨'
  if (lower.includes('bear') || lower.includes('sell')) return '看跌'
  return '中性'
}

// 评级里的主导标签：CN 是中文标签,US 是提供方的英文键。
export const dominantZh = (key: unknown): string => recommendationZh(key)

export const ratingZh = (key: unknown): string => {
  const names: Record<string, string> = {
    excellent: '优秀',
    good: '良好',
    fair: '一般',
    poor: '偏弱',
    very_poor: '很弱',
  }
  return typeof key === 'string' ? (names[key] ?? key) : ''
}

// 技术指标各自的信号(日线引擎 signals 块的取值)。
export const signalZh = (key: unknown): string => {
  const names: Record<string, string> = {
    overbought: '超买',
    oversold: '超卖',
    bullish: '看涨',
    bearish: '看跌',
    neutral: '中性',
    high: '放量',
    above_average: '高于常态',
    low: '缩量',
    normal: '正常',
  }
  return typeof key === 'string' ? (names[key] ?? key) : ''
}

// 趋势强弱(ADX 分档)：低于 20 时方向标签描述的是区间,不是值得相信的趋势。
export const strengthZh = (key: unknown): string => {
  const names: Record<string, string> = {
    weak: '走势偏弱',
    developing: '正在走强',
    strong: '走势较强',
    very_strong: '走势很强',
  }
  return typeof key === 'string' ? (names[key] ?? key) : ''
}
