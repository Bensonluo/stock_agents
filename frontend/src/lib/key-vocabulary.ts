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

// 行业名:数据源给的是英文(yfinance 的 Yahoo 板块名,或全球行业分类标准 GICS 的板块名),
// 读者看到的是中文;表里没有的名字原样保留,已经是中文的不变。
export const sectorZh = (name: unknown): string => {
  const names: Record<string, string> = {
    // Yahoo 板块名
    'Basic Materials': '基础材料',
    'Consumer Cyclical': '可选消费',
    'Consumer Defensive': '日常消费',
    'Financial Services': '金融服务',
    // 全球行业分类标准(GICS)板块名
    'Communication Services': '通信服务',
    'Consumer Discretionary': '可选消费',
    'Consumer Staples': '日常消费',
    Energy: '能源',
    Financials: '金融',
    'Health Care': '医疗保健',
    Healthcare: '医疗保健',
    Industrials: '工业',
    'Information Technology': '信息技术',
    Materials: '材料',
    'Real Estate': '房地产',
    Technology: '信息技术',
    Utilities: '公用事业',
  }
  return typeof name === 'string' ? (names[name] ?? name) : ''
}

// 证据来源:引擎写的是内部名(财务指标、财务报表、历史行情),读者看到的是中文;
// 表里没有的名字原样保留。
// 市场名:各处写法不一(小写的 us / cn,大写的 US / HK),读者看到的是中文;
// 表里没有的名字原样保留。
export const marketZh = (name: unknown): string => {
  const names: Record<string, string> = { us: '美股', cn: 'A 股', hk: '港股' }
  return typeof name === 'string' ? (names[name.toLowerCase()] ?? name) : ''
}

export const evidenceSourceZh = (name: unknown): string => {
  const names: Record<string, string> = {
    financial_metrics: '财务指标',
    financial_statements: '财务报表',
    market_data_history: '历史行情',
  }
  return typeof name === 'string' ? (names[name] ?? name) : ''
}

const DATA_SOURCE_PROVIDERS: Array<[RegExp, string]> = [
  [/^yahoo-api/, 'Yahoo'],
  [/^yfinance/, 'Yahoo'],
  [/^tencent/, '腾讯'],
  [/^eastmoney/, '东方财富'],
  [/^em(?=-)/, '东方财富'],
  [/^akshare/, 'AkShare'],
  [/^alphavantage/, 'Alpha Vantage'],
  [/^sina/, '新浪'],
  [/^stooq/, 'Stooq'],
  [/^finnhub/, 'Finnhub'],
]

const DATA_SOURCE_LEGS: Record<string, string> = {
  hist: '历史行情',
  benchmark: '基准行情',
  'cn-hist': 'A 股历史行情',
  'hk-hist': '港股历史行情',
  'us-hist': '美股历史行情',
  'cn-statements': 'A 股报表',
  'sector-benchmark': '行业基准',
  news: '新闻',
  'news-cn': '新闻',
}

// A data-source name is a provider key joined to what it fetches (`yfinance-hist`,
// `tencent-benchmark`). The provider is named as a reader knows it and the leg as
// what it fetches; a name either half fails to name is kept as stated.
export function dataSourceZh(name: unknown): string {
  if (typeof name !== 'string' || name === '') return ''
  for (const [pattern, providerZh] of DATA_SOURCE_PROVIDERS) {
    const matched = pattern.exec(name)?.[0]
    if (!matched) continue
    const legZh = DATA_SOURCE_LEGS[name.slice(matched.length + 1)]
    return legZh ? `${providerZh} ${legZh}` : `${providerZh} ${name.slice(matched.length + 1)}`
  }
  return name
}
