import { researchZh } from './research-zh'
import { reviewZh } from './reviews-zh'

const operators: Record<string, string> = { '>=': '不低于', '>': '高于', '<=': '不高于', '<': '低于', '==': '等于' }

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}

export function rawReading(value: unknown): string {
  if (value == null) return '未提供'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

export function readingValue(value: unknown, unit: unknown, difference = false): string {
  if ((typeof value !== 'number' && typeof value !== 'string') || value === '') return rawReading(value)
  const number = Number(value)
  if (!Number.isFinite(number)) return rawReading(value)
  if (unit === 'ratio') return `${(number * 100).toFixed(Math.min(10, Math.max(1, (String(value).split('.')[1]?.length ?? 0) - 2)))}${difference ? ' 个百分点' : '%'}`
  if (unit === 'amount' || unit === 'currency' || unit === 'CNY' || unit === 'USD') return number.toLocaleString('en-US', { maximumFractionDigits: 20 })
  return rawReading(value)
}

export function readingCondition(reading: Record<string, unknown>): string | null {
  const rule = record(reading.rule_version)
  const benchmark = record(reading.benchmark)
  const evidence = record(reading.evidence)
  const metric = rule?.metric ?? evidence?.metric
  const operator = rule?.operator ?? benchmark?.operator
  const threshold = rule?.threshold ?? benchmark?.threshold
  if (typeof metric !== 'string' || typeof operator !== 'string' || !operators[operator] || threshold == null) return null
  const unit = rule?.unit ?? benchmark?.unit ?? evidence?.unit
  const period = rule?.target_period ?? evidence?.target_period ?? (typeof reading.window === 'string' ? reading.window : null)
  return `${researchZh(metric)} ${operators[operator]} ${readingValue(threshold, unit)}${period != null ? ` · 报告期 ${rawReading(period)}` : ''}`
}

export function readingWindow(window: unknown): string {
  const fields = record(window)
  // A direction is watched for a number of daily bars ahead, not between dates.
  if (fields && typeof fields.horizon_bars === 'number' && Number.isInteger(fields.horizon_bars) && fields.horizon_bars > 0 && Object.keys(fields).length === 1) {
    return `未来 ${fields.horizon_bars} 个交易日（按日线 bar 计）`
  }
  if (typeof fields?.start === 'string' && typeof fields.end === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(fields.start) && /^\d{4}-\d{2}-\d{2}$/.test(fields.end)) {
    const start = Date.parse(`${fields.start}T00:00:00Z`)
    const end = Date.parse(`${fields.end}T00:00:00Z`)
    if (Number.isFinite(start) && Number.isFinite(end) && end >= start && new Date(start).toISOString().slice(0, 10) === fields.start && new Date(end).toISOString().slice(0, 10) === fields.end) {
      return `${fields.start} 至 ${fields.end}（${(end - start) / 86400000 + 1} 天）`
    }
  }
  return rawReading(window)
}

export function readingPhrase(value: unknown): string {
  if (typeof value === 'string') return reviewZh(value)
  if (Array.isArray(value)) return value.map(readingPhrase).join('；')
  return rawReading(value)
}

export function readingUnit(reading: Record<string, unknown>): unknown {
  return record(reading.evidence)?.unit ?? record(reading.rule_version)?.unit ?? record(reading.benchmark)?.unit
}
