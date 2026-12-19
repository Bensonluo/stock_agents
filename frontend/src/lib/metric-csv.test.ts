// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest'

import type { MetricCardGroup } from '@/components/quant/MetricCardGroups'

import { downloadMetricsCsv, metricsCsv } from './metric-csv'

const groups: MetricCardGroup[] = [
  { title: 'Returns', cards: [{ label: 'Total Return', value: '+12.30%' }] },
  {
    title: 'Drawdown',
    cards: [
      { label: 'Max Drawdown', value: '-8.10%' },
      // A value holding the separator and a quote is quoted the RFC 4180 way.
      { label: 'Recovery Factor', value: '1.95, "net"' },
    ],
  },
  // A group with no card states no row.
  { title: 'Book', cards: [] },
]

describe('metric csv', () => {
  it('states each card under its section, quoted where the CSV needs it', () => {
    expect(metricsCsv(groups)).toBe(
      [
        'section,metric,value',
        'Returns,Total Return,+12.30%',
        'Drawdown,Max Drawdown,-8.10%',
        'Drawdown,Recovery Factor,"1.95, ""net"""',
        '',
      ].join('\r\n'),
    )
  })

  it('hands the text to a download named as asked, and lets the link go', () => {
    const createObjectURL = vi.fn(() => 'blob:metrics')
    const revokeObjectURL = vi.fn()
    Object.defineProperty(URL, 'createObjectURL', { value: createObjectURL, configurable: true })
    Object.defineProperty(URL, 'revokeObjectURL', { value: revokeObjectURL, configurable: true })
    const clicks: { download: string; href: string }[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicks.push({ download: this.download, href: this.href })
    })

    downloadMetricsCsv(groups, 'quant-backtest-metrics.csv')

    expect(createObjectURL).toHaveBeenCalledTimes(1)
    expect(clicks).toEqual([{ download: 'quant-backtest-metrics.csv', href: 'blob:metrics' }])
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:metrics')
  })

  it('states only the header for groups without a card, and downloads nothing for them', () => {
    const createObjectURL = vi.fn(() => 'blob:none')
    Object.defineProperty(URL, 'createObjectURL', { value: createObjectURL, configurable: true })

    expect(metricsCsv([{ title: 'Book', cards: [] }])).toBe('section,metric,value\r\n')
    downloadMetricsCsv([{ title: 'Book', cards: [] }], 'empty.csv')
    expect(createObjectURL).not.toHaveBeenCalled()
  })
})
