'use client'

import { useState } from 'react'
import { ListChecks } from 'lucide-react'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { stampToMinute } from '@/lib/format'
import { evidenceSourceZh } from '@/lib/key-vocabulary'

// 一条证据记录：一个指标当次的数值、量纲、时间、来源与公式。
// 没有名字只有 note 的是一句说明(有评分但没有留下逐项证据)。
export interface EvidenceRecord {
  metric_id?: string
  name?: string
  value?: number | string | null
  unit?: string | null
  as_of?: string | null
  source?: string
  formula?: string | null
  note?: string
}

export interface EvidenceIndexSectionProps {
  evidenceIndex: Record<string, EvidenceRecord[]>
  // 只列这一个代码的记录(页面选中某个标的时)；不传则全列。
  only?: string | null
  // 给了标题就装进一张带标题的卡片，卡片下带一句说明；不给就只是一段可展开的记录。
  title?: string
}

const isNote = (record: EvidenceRecord): boolean => !record.name && !!record.note

// 证据清单：管线报告与智能体报告共用，每个代码一条可展开的记录。
export function EvidenceIndexSection({ evidenceIndex, only, title }: EvidenceIndexSectionProps) {
  const [open, setOpen] = useState<string | null>(null)
  const entries = Object.entries(evidenceIndex || {}).filter(([, records]) =>
    Array.isArray(records) && records.length > 0,
  )
  if (entries.length === 0) return null
  const list = (
    <div className="space-y-2">
      {entries.map(([symbol, records]) => (
        <div key={symbol} hidden={!!only && symbol !== only} className="print-break print-evidence border border-slate-200 rounded-lg">
          <button
            type="button"
            onClick={() => setOpen(open === symbol ? null : symbol)}
            className="w-full flex items-center justify-between px-3 py-2 text-sm font-medium hover:bg-slate-50 rounded-lg"
          >
            <span>{symbol} · {records.length} 条证据</span>
            <span className="text-xs text-slate-500">{open === symbol ? '收起' : '展开'}</span>
          </button>
          <div hidden className="print-evidence px-3 pt-2 text-sm font-medium">{symbol} · {records.length} 条证据</div>
            <div hidden={open !== symbol} className="print-evidence px-3 pb-3 space-y-2">
              {records.filter(isNote).map((record, i) => (
                <div key={`note-${i}`} className="text-xs text-slate-500">
                  <p>{record.note}</p>
                  <p hidden className="print-evidence break-all">
                    {[record.metric_id, record.value, record.unit, record.as_of, record.source, record.formula]
                      .filter((value) => value != null && value !== '').join(' · ')}
                  </p>
                </div>
              ))}
              {records.some((record) => !isNote(record)) && (
                <ScrollRegion className="overflow-x-auto print:overflow-visible">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-left text-slate-500 border-b border-slate-200">
                        <th scope="col" className="py-1 pr-3">指标</th>
                        <th scope="col" className="py-1 pr-3">数值</th>
                        <th scope="col" className="py-1 pr-3">单位</th>
                        <th scope="col" className="py-1 pr-3">截至</th>
                        <th scope="col" className="py-1 pr-3">来源</th>
                        <th scope="col" className="py-1">公式</th>
                      </tr>
                    </thead>
                    <tbody>
                      {records
                        .filter((record) => !isNote(record))
                        .map((record, i) => (
                          <tr key={record.metric_id || i} className="border-b border-slate-100 align-top">
                            <td className="py-1 pr-3 font-medium text-slate-700">
                              {record.name || record.metric_id}
                              {record.name && record.metric_id && <div className="break-all text-slate-500">{record.metric_id}</div>}
                              {record.note && <div className="font-normal">{record.note}</div>}
                            </td>
                            <td className="py-1 pr-3">{record.value ?? '—'}</td>
                            <td className="py-1 pr-3 text-slate-500">{record.unit}</td>
                            <td className="py-1 pr-3 text-slate-500 whitespace-nowrap">{stampToMinute(record.as_of)}</td>
                            <td className="py-1 pr-3 text-slate-500">{evidenceSourceZh(record.source)}</td>
                            <td className="py-1 text-slate-500 break-all">{record.formula}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </ScrollRegion>
              )}
            </div>
        </div>
      ))}
    </div>
  )
  if (!title) return list
  return (
    <Card className="print-break" data-section-title={title}>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <ListChecks className="h-4 w-4" />
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {list}
        <p className="mt-2 text-xs text-slate-500">每个数字可溯源：指标当次的数值、时间、来源与公式。</p>
      </CardContent>
    </Card>
  )
}
