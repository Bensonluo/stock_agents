// Pure formatting helpers shared by the result page. Extracted verbatim
// from app/result/page.tsx (iteration 125) so they can be regression-tested
// — these encode the money/currency semantics mirrored from the backend's
// _liquidity_block / market-cap conventions.

// Reads a whole number as a reader would say it, in groups of three
// ("1000000" → "1,000,000"); anything that is not a whole number reads nothing.
export function groupDigits(value: string): string | null {
  const text = value.trim()
  if (!/^\d+$/.test(text)) return null
  return Number(text).toLocaleString('en-US')
}

// 格式化数字
export function formatNumber(num: number | undefined, decimals = 2): string {
  if (num === undefined || num === null || isNaN(num as number)) return '-'
  return (num as number).toFixed(decimals)
}

// 报表原值按中文量级读（4.21e10 → "421.0亿"；不足一万的保留一位小数）。
// 趋势块不带币种，所以只给量级词，不加货币符号。
export function formatAmountScale(num: number): string {
  const abs = Math.abs(num)
  if (abs < 1e4) return num.toFixed(1)
  if (abs < 1e8) return `${(num / 1e4).toFixed(1)}万`
  if (abs < 1e12) return `${(num / 1e8).toFixed(1)}亿`
  return `${(num / 1e12).toFixed(2)}万亿`
}

// 格式化比率（0.31 → "31.0%"；VaR/回撤为负值原样带符号）
export function formatPercent(num: number | undefined | null, decimals = 1): string {
  if (num === undefined || num === null || isNaN(num)) return '-'
  return `${(num * 100).toFixed(decimals)}%`
}

// 格式化成交额（按币种本地化缩写：1500000 → "150万" / "1.5M"；2.5e9 → "25.0亿" / "2.5B"）
export function formatAdv(num: number | undefined | null, currency: string): string {
  if (num === undefined || num === null || isNaN(num)) return '-'
  // CNY reads on the Chinese scale (万, 亿, 万亿), so a large turnover stays short enough to read.
  if (currency === 'CNY') {
    if (num >= 1e12) return `${(num / 1e12).toFixed(2)}万亿`
    if (num >= 1e8) return `${(num / 1e8).toFixed(1)}亿`
    return `${(num / 10000).toFixed(0)}万`
  }
  if (num >= 1e12) return `${(num / 1e12).toFixed(1)}T`
  if (num >= 1e9) return `${(num / 1e9).toFixed(1)}B`
  return `${(num / 1e6).toFixed(1)}M`
}

// 格式化货币（CNY → ¥，HKD → HK$，其余 $）
export function formatCurrency(num: number | undefined, currency?: string): string {
  if (num === undefined || num === null || isNaN(num)) return '-'
  const symbol = currency === 'CNY' ? '¥' : currency === 'HKD' ? 'HK$' : '$'
  return `${symbol}${num.toFixed(2)}`
}

// 按标的推断币种（镜像后端 _liquidity_block 语义）：6 位数字 → CNY，
// .HK → HKD，其余 USD。仅在 overview 未带 currency 时兜底。
export function currencyForSymbol(symbol: string): string {
  if (symbol.toUpperCase().includes('.HK')) return 'HKD'
  if (/^\d{6}$/.test(symbol)) return 'CNY'
  return 'USD'
}

// The money a backtest counts in is the stock's own price unit, named for a form label.
export function cashUnitZh(symbol: string): string {
  const unit: Record<string, string> = { CNY: '人民币', HKD: '港元', USD: '美元' }
  return unit[currencyForSymbol(symbol)] ?? '美元'
}

// A walk-forward names its market rather than a stock; the market states the money it counts in.
const MARKET_UNIT_ZH: Record<string, string> = { us: '美元', cn: '人民币' }

export function marketCashUnitZh(market: string): string {
  return MARKET_UNIT_ZH[market.toLowerCase()] ?? '美元'
}

// The sign that stands before an amount in the stock's own price unit.
export function moneySymbol(symbol: string): string {
  const sign: Record<string, string> = { CNY: '¥', HKD: 'HK$', USD: '$' }
  return sign[currencyForSymbol(symbol)] ?? '$'
}

// 格式化市值（CNY 按亿，USD 按 B —— A 股市值以亿计是本土惯例）
export function formatMarketCap(num: number | undefined | null, currency?: string): string {
  if (num === undefined || num === null || isNaN(num)) return '-'
  // A CNY cap reads on the Chinese scale, its 亿 grouped so a five-figure one is read at a glance.
  if (currency === 'CNY') {
    if (num >= 1e12) return `¥${(num / 1e12).toFixed(2)}万亿`
    return `¥${Math.round(num / 1e8).toLocaleString('en-US')}亿`
  }
  // An HK cap is stated in HKD, whose sign is not the dollar's.
  const prefix = currency === 'HKD' ? 'HK$' : '$'
  if (num >= 1e12) return `${prefix}${(num / 1e12).toFixed(2)}T`
  return `${prefix}${(num / 1e9).toFixed(2)}B`
}

// Sparkline 线色（SVG hex，趋势同色系：emerald-500 / red-500 / slate-400）
export function sparkColor(trend: string | undefined): string {
  if (trend === 'bullish' || trend === 'strong_bullish') return '#10b981'
  if (trend === 'bearish' || trend === 'strong_bearish') return '#ef4444'
  return '#94a3b8'
}

// 带符号百分比（回测三表单共用：+31.2% / -5.6%；0 按 + 计——pinned as-is）
export function formatSignedPercent(value: number, digits = 1): string {
  return `${value >= 0 ? '+' : ''}${(value * 100).toFixed(digits)}%`
}

// 统计值格式化（SignalQualityCard 指标瓦片/行共用，iteration 129 逐字提取）：
// 缺数渲染 em dash「—」——该卡指标位的既定风格，与金额类的 "-" 是两种页面
// 惯例，各自保真；NaN 落「—」同本文件 honest-guard 约定（wire 上不会出现）。
export function formatStat(value: number | null | undefined, digits = 3): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '—'
  return value.toFixed(digits)
}

// 相对时间（monitoring 页：秒/分钟/小时三档；未来时间戳钳到 0 秒，无效输入 → null）
export function relativeTime(iso: string | null): string | null {
  if (!iso) return null
  const ms = Date.now() - new Date(iso).getTime()
  if (Number.isNaN(ms)) return null
  const seconds = Math.max(0, Math.floor(ms / 1000))
  if (seconds < 60) return `${seconds} 秒前`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} 分钟前`
  return `${Math.floor(minutes / 60)} 小时前`
}

// A chart axis label for a point in time: the day, without the time or the
// zone a route states it with ("2022-03-04 00:00:00-05:00" is each bar of the
// single-symbol backtest). A label that is not a timestamp passes as it is.
export function axisDay(value: string): string {
  const match = /^(\d{4}-\d{2}-\d{2})[T ]/.exec(value)
  return match ? match[1] : value
}

/** A record's time stamp to the minute, `2026-12-18 13:42`; a value that is not one is stated as given. */
export function stampToMinute(value: string | null | undefined): string | null | undefined {
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(value ?? '')
  return match ? `${match[1]} ${match[2]}` : value
}
