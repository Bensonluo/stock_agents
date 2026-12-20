import type { MetricCardGroup } from '@/components/quant/MetricCardGroups'
import { metricLabelZh, metricSectionZh, metricValueZh } from '@/lib/metric-label-zh'

/** A field holding the separator, a quote or a line break, quoted the RFC 4180 way. */
function csvField(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value
}

/**
 * The cards of a result's metric groups as a CSV a spreadsheet opens: one row
 * per card under its section, each value as the page states it, the section and the
 * metric named as the page names them.
 */
export function metricsCsv(groups: MetricCardGroup[], notes: Array<{ label: string; value: string }> = []): string {
  const rows = ['分组,指标,数值']
  for (const group of groups) {
    for (const card of group.cards) {
      rows.push([metricSectionZh(group.title), metricLabelZh(card.label), metricValueZh(card.value)].map(csvField).join(','))
    }
  }
  for (const note of notes) {
    const safeValue = /^[=+@\-\t\r]/.test(note.value) ? `'${note.value}` : note.value
    const prefix = '测试期空仓原因 · '
    const cashRow = note.label.startsWith(prefix)
    rows.push([cashRow ? '测试期空仓原因' : '数据范围', cashRow ? note.label.slice(prefix.length) : note.label, safeValue].map(csvField).join(','))
  }
  return rows.join('\r\n') + '\r\n'
}

/** Downloads the CSV under the name a surface gives its result; nothing when it states no card. */
export function downloadMetricsCsv(groups: MetricCardGroup[], filename: string, notes: Array<{ label: string; value: string }> = []): void {
  if (!groups.some((group) => group.cards.length > 0)) return
  const url = URL.createObjectURL(new Blob([metricsCsv(groups, notes)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
