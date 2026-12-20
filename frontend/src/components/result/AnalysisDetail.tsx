'use client'

import { Button } from '@/components/ui/button'
import { formatNumber } from '@/lib/format'
import { detailReader, type DetailKind } from './analysis-detail-reader'

const METRIC_LABELS: Record<string, string> = {
  rsi: 'RSI',
  macd: 'MACD',
  sma_20: '20日均线',
  sma_50: '50日均线',
  trend: '趋势',
  pe_ratio: '市盈率',
  pb_ratio: '市净率',
  revenue_growth: '营收增长',
  eps: '每股收益',
  roe: '净资产收益率',
  debt_to_equity: '负债率',
  overall: '综合评价',
  signal: '信号',
  recommendation: '建议',
}

// 原始字段：按出现先后罗列每个标量,只在展开后出现。
const rawMetrics = (data: Record<string, unknown>): { label: string; value: string | number }[] => {
  const metrics: { label: string; value: string | number }[] = []
  const walk = (obj: Record<string, unknown>, prefix = '') => {
    for (const [key, value] of Object.entries(obj)) {
      if (typeof value === 'string' || typeof value === 'number') {
        metrics.push({
          label: METRIC_LABELS[key] ?? METRIC_LABELS[prefix + key] ?? key.replace(/_/g, ' '),
          value: typeof value === 'number' ? formatNumber(value) : value,
        })
      } else if (typeof value === 'object' && value !== null) {
        walk(value as Record<string, unknown>, key + '_')
      }
    }
  }
  walk(data)
  return metrics
}

const Tiles = ({ rows }: { rows: { label: string; value: string }[] }) => (
  <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
    {rows.map((metric, i) => (
      <div key={i} className="p-3 bg-slate-50 rounded-lg">
        <p className="text-xs text-slate-500 mb-1">{metric.label}</p>
        <p className="font-medium truncate">{metric.value}</p>
      </div>
    ))}
  </div>
)

interface AnalysisDetailProps {
  data: unknown
  kind: DetailKind
  expanded: boolean
  onToggle: () => void
}

// 分析详情：读得出(技术面/基本面)时先给挑好的指标,原始字段收在按钮后面；
// 读不出时照旧罗列原始字段。
export function AnalysisDetail({ data, kind, expanded, onToggle }: AnalysisDetailProps) {
  if (!data || typeof data !== 'object') return <p className="text-slate-500">暂无数据</p>
  const record = data as Record<string, unknown>
  if (kind === 'technical') {
    const entries = Object.entries(record)
    const unavailable = entries.filter(([, value]) =>
      value !== null && typeof value === 'object' && 'status' in value &&
      (value.status === 'insufficient_data' || value.status === 'unavailable'))
    if (unavailable.length > 0) {
      const available = Object.fromEntries(entries.filter(([symbol]) =>
        !unavailable.some(([missing]) => missing === symbol)))
      return (
        <div className="space-y-3">
          {unavailable.map(([symbol, value]) => (
            <p key={symbol} className="text-sm text-slate-500">
              {entries.length > 1 && `${symbol}：`}⚠ 行情数据不可用（{value !== null && typeof value === 'object' && 'status' in value && value.status === 'insufficient_data' ? '历史数据不足' : '未获取到行情数据'}），未生成技术分析
            </p>
          ))}
          {Object.keys(available).length > 0 && (
            <AnalysisDetail data={available} kind={kind} expanded={expanded} onToggle={onToggle} />
          )}
        </div>
      )
    }
  }
  const reading = detailReader(kind, record)
  if (kind === 'fundamental' && !reading && Object.values(record).some((value) =>
    value !== null && typeof value === 'object' && 'rating' in value &&
    value.rating === 'insufficient_data')) {
    return <p className="text-sm text-slate-500">基本面数据不足，暂无建议</p>
  }

  if (!reading) {
    const metrics = rawMetrics(record)
    const shown = expanded ? metrics : metrics.slice(0, 6)
    return (
      <div className="space-y-3">
        {shown.length > 0 ? (
          <>
            <Tiles rows={shown.map((m) => ({ label: m.label, value: String(m.value) }))} />
            {metrics.length > 6 && (
              <Button variant="ghost" size="sm" onClick={onToggle} className="w-full">
                {expanded ? '收起' : `查看更多 (${metrics.length - 6})`}
              </Button>
            )}
          </>
        ) : (
          <p className="text-slate-500">暂无详细数据</p>
        )}
      </div>
    )
  }

  const raw = rawMetrics(record)
  return (
    <div className="space-y-3">
      {reading.map(({ symbol, rows }) => (
        <div key={symbol} className={reading.length > 1 ? 'space-y-2' : undefined}>
          {reading.length > 1 && <p className="text-sm font-medium text-slate-700">{symbol}</p>}
          <Tiles rows={rows} />
        </div>
      ))}
      {raw.length > 0 && (
        <>
          <Button variant="ghost" size="sm" onClick={onToggle} className="w-full">
            {expanded ? '收起原始字段' : `查看原始字段 (${raw.length})`}
          </Button>
          {expanded && <Tiles rows={raw.map((m) => ({ label: m.label, value: String(m.value) }))} />}
        </>
      )}
    </div>
  )
}
