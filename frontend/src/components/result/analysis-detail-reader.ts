// 分析详情的读者读法：技术面与基本面两块不按字段出现的先后罗列原值,
// 而是按投资者读报告的顺序挑出指标,写上中文名称和它自己的量纲
// (比率给百分数,估值给倍数)。记账字段(symbol/status/as of)不进读数,
// 需要时由页面上的「原始字段」展开。键不在数据里就不出这一行。

import { ratingZh, recommendationZh, signalZh, strengthZh, trendKeyZh } from '@/lib/key-vocabulary'
import { SCORE_PARTS as COMPONENTS, readScorePart } from '@/lib/score-parts'
import { qualityReading } from '@/lib/quality-reading'

export type DetailKind = 'technical' | 'fundamental' | 'other'

export interface ReaderRow {
  label: string
  value: string
}

export interface SymbolReading {
  symbol: string
  rows: ReaderRow[]
}

const num = (value: unknown, digits = 2): string | null =>
  typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : null

const pct = (value: unknown): string | null => {
  const read = num(typeof value === 'number' ? value * 100 : value, 1)
  return read === null ? null : `${read}%`
}

type Scale = 'num' | 'pct'


const METRICS: { key: string; label: string; scale: Scale; digits?: number }[] = [
  { key: 'roe', label: '净资产收益率', scale: 'pct' },
  { key: 'roa', label: '总资产收益率', scale: 'pct' },
  { key: 'profit_margin', label: '净利率', scale: 'pct' },
  { key: 'operating_margin', label: '营业利润率', scale: 'pct' },
  { key: 'pe_ratio', label: '市盈率', scale: 'num' },
  { key: 'pb_ratio', label: '市净率', scale: 'num' },
  { key: 'ps_ratio', label: '市销率', scale: 'num' },
  { key: 'ev_ebitda', label: 'EV/EBITDA', scale: 'num' },
  { key: 'debt_to_equity', label: '负债权益比', scale: 'num' },
  { key: 'current_ratio', label: '流动比率', scale: 'num' },
  { key: 'quick_ratio', label: '速动比率', scale: 'num' },
  { key: 'revenue_growth', label: '营收增长', scale: 'pct' },
  { key: 'earnings_growth', label: '盈利增长', scale: 'pct' },
]

const asRecord = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}

const row = (label: string, value: string | null): ReaderRow[] => (value === null ? [] : [{ label, value }])

const technicalReading = (block: Record<string, unknown>): ReaderRow[] => {
  const indicators = asRecord(block.indicators)
  const signals = asRecord(block.signals)
  const macd = asRecord(indicators.macd)
  const support = asRecord(block.support)
  const resistance = asRecord(block.resistance)
  const macdText =
    num(macd.macd) === null
      ? null
      : `${num(macd.macd)}${num(macd.signal) === null ? '' : `（信号 ${num(macd.signal)}）`}`
  const resistanceText = [num(resistance.r1), num(resistance.r2)].filter((v) => v !== null).join(' / ')
  const atr = num(indicators.atr_pct, 1)
  const atrText = row('ATR 占比', atr === null ? null : `${atr}%`)
  const strength =
    typeof signals.trend_strength === 'string' ? `（${strengthZh(signals.trend_strength)}）` : ''
  const trend = typeof signals.trend === 'string' ? `${trendKeyZh(signals.trend)}${strength}` : null
  const named: [string, unknown][] = [
    ['RSI', signals.rsi],
    ['MACD', signals.macd],
    ['布林带', signals.bollinger],
    ['成交量', signals.volume],
  ]
  const signalText = named
    .filter(([, key]) => typeof key === 'string')
    .map(([label, key]) => `${label} ${signalZh(key)}`)
    .join(' · ')
  return [
    ...row('趋势', trend),
    ...row('指标信号', signalText || null),
    ...row('现价', num(block.current_price)),
    ...row('20日均线', num(indicators.sma_20)),
    ...row('50日均线', num(indicators.sma_50)),
    ...row('200日均线', num(indicators.sma_200)),
    ...row('RSI(14)', num(indicators.rsi, 1)),
    ...row('MACD', macdText),
    // atr_pct 在数据里已是百分数(2.2 = 2.2%),不是比率
    ...atrText,
    ...row('ADX', num(indicators.adx, 1)),
    ...row('量比', num(indicators.volume_ratio)),
    ...row('支撑', num(support.s1)),
    ...row('阻力', resistanceText || null),
  ]
}

const fundamentalReading = (block: Record<string, unknown>): ReaderRow[] => {
  const overall = asRecord(block.overall_score)
  const score = num(overall.score, 0)
  const rating = ratingZh(overall.rating) || null
  const scoreText = score === null ? null : rating === null ? score : `${score} · ${rating}`
  const recommendation =
    recommendationZh(block.recommendation) || null
  const components = COMPONENTS.flatMap(({ key, label }) => {
    const part = readScorePart(block, key)
    const componentScore = part ? num(part.score, 0) : null
    const componentRating = ratingZh(part?.rating) || null
    const text =
      componentScore === null
        ? null
        : componentRating === null
          ? componentScore
          : `${componentScore} · ${componentRating}`
    return row(label, text)
  })
  const metrics = METRICS.flatMap(({ key, label, scale, digits }) => {
    const found = COMPONENTS.find(
      ({ key: component }) => readScorePart(block, component)?.details[key] !== undefined,
    )
    const value = found ? readScorePart(block, found.key)?.details[key] : undefined
    return row(label, scale === 'num' ? num(value, digits) : pct(value))
  })
  const qualityRows = qualityReading(block.quality).map(({ label, value }) => ({ label, value }))
  return [...row('综合评分', scoreText), ...row('建议', recommendation), ...components, ...metrics, ...qualityRows]
}

const READER: Record<DetailKind, (block: Record<string, unknown>) => ReaderRow[]> = {
  technical: technicalReading,
  fundamental: fundamentalReading,
  other: () => [],
}

// 读不出(数据不是按代码分组、一条指标也没有)时返回 null,页面照原样罗列。
// The block the pipeline page reads a fundamental reading from: what the report states for each
// symbol when it states any (it carries the quality readings the analysis block does not), else the
// analysis block itself.
export const fundamentalDetailSource = (
  stated: unknown,
  analysis: unknown,
): Record<string, unknown> => (Object.keys(asRecord(stated)).length > 0 ? asRecord(stated) : asRecord(analysis))

export const detailReader = (kind: DetailKind, data: unknown): SymbolReading[] | null => {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) return null
  const readings = Object.entries(data as Record<string, unknown>)
    .map(([symbol, block]) => ({ symbol, rows: READER[kind](asRecord(block)) }))
    .filter((reading) => reading.rows.length > 0)
  return readings.length > 0 ? readings : null
}
