// Field names an experiment plan states, as a reader meets them; anything else keeps its key.
const FIELD_NAMES_ZH: Record<string, string> = {
  selection_bars: '选股段 bar 数',
  selection_range: '选股段起止',
  range: '起止日期',
  bars: 'bar 数',
  selection_may_read: '选股段是否可读取',
  impact_coeff: '冲击成本系数',
  limitation: '局限',
  min: '下限',
  max: '上限',
  selection_buffer: '选股缓冲',
  total_return: '总收益',
  sharpe: '夏普比率',
  max_drawdown: '最大回撤',
  // The cost model of a backtest, as fractions of traded value.
  commission_rate: '佣金费率',
  min_commission: '单笔最低佣金',
  stamp_tax: '印花税（仅卖出）',
  transfer_fee: '过户费',
  slippage_rate: '滑点（买卖两侧各付）',
  // An order as a ledger states it.
  symbol: '代码',
  side: '方向',
  quantity: '数量',
  notional: '金额',
}

// Cost rates stated as decimal strings; read as percents with the digits they carry.
const RATE_KEYS: ReadonlySet<string> = new Set(['commission_rate', 'stamp_tax', 'transfer_fee', 'slippage_rate'])

const rateReading = (text: string): string => {
  const read = formatPercent(Number(text), 4)
  return read.replace(/\.?0+%$/, '%')
}

// An order's side, as the ledger's key states it.
const SIDE_ZH: Record<string, string> = { buy: '买入', sell: '卖出' }

const rateOrScalar = (key: string, value: unknown): string | null => {
  if (key === 'side' && typeof value === 'string' && value in SIDE_ZH) return SIDE_ZH[value]
  const read = scalar(value)
  return read !== null && RATE_KEYS.has(key) && /^\d+(\.\d+)?$/.test(read) ? rateReading(read) : read
}
import { formatPercent } from '@/lib/format'
import { metricLabelZh } from '@/lib/metric-label-zh'

const SENTENCES_ZH: Record<string, string> = {
  'starts from cash without pre-test warmup': '测试段从现金开始，不用测试段之前的数据预热',
}

const DATE_LIKE = /^\d{4}-\d{2}-\d{2}(?:.*)?$/

const isDateLike = (value: unknown): value is string => typeof value === 'string' && DATE_LIKE.test(value)

const scalar = (value: unknown): string | null =>
  typeof value === 'string' ? SENTENCES_ZH[value] ?? value
    : typeof value === 'number' || typeof value === 'boolean' ? String(value)
    : null

const isPlainObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/** A field's name in Chinese where this build names it; otherwise the key as stated. */
export const fieldNameZh = (key: string): string => FIELD_NAMES_ZH[key] ?? key

/** One reading of a flat record: `key：value` pairs, each value read the same way. */
export function pairsReading(value: unknown): string {
  if (value == null) return '无'
  const plain = scalar(value)
  if (plain !== null) return plain
  if (Array.isArray(value)) {
    if (value.length === 2 && isDateLike(value[0]) && isDateLike(value[1])) return `${value[0]} 至 ${value[1]}`
    if (value.every((item) => scalar(item) !== null)) return value.map((item) => scalar(item)).join('、') || '无'
    return value.map((item, i) => `${i + 1}. ${pairsReading(item)}`).join('；') || '无'
  }
  if (isPlainObject(value)) {
    return Object.entries(value)
      .map(([key, inner]) => `${fieldNameZh(key)}：${rateOrScalar(key, inner) ?? pairsReading(inner)}`)
      .join('；') || '无'
  }
  return String(value)
}

// Backtest metrics stated as a share of one; each is read as a percent on every result page.
const SHARE_KEYS: ReadonlySet<string> = new Set([
  'total_return', 'annualized_return', 'cagr', 'max_drawdown', 'benchmark_max_drawdown',
  'buy_hold_return', 'benchmark_return', 'upside_capture', 'downside_capture', 'win_rate',
  'volatility_annualized',
])

const titleCase = (key: string) => key.split('_').map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(' ')

/** A metric's name: the plan words first, then the name its cards carry; an unlisted key stays as stated. */
export function metricNameZh(key: string): string {
  const listed = fieldNameZh(key)
  if (listed !== key) return listed
  const title = titleCase(key)
  const named = metricLabelZh(title)
  return named === title ? key : named
}

/** A metric's value: a share of one as a percent, anything else as the record states it. */
export function metricValueReading(key: string, value: unknown): string {
  if (typeof value === 'number' && SHARE_KEYS.has(key)) return formatPercent(value)
  return pairsReading(value)
}
