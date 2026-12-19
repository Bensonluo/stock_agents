// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { MetricCardGroups } from './MetricCardGroups'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const groups = [{ title: 'Returns', cards: [{ label: 'Total Return', value: '+12.30%' }] }]

describe('MetricCardGroups', () => {
  it('states no export when a surface names no file: the cards alone', () => {
    const { container } = render(<MetricCardGroups columns="grid-cols-2" groups={groups} />)

    expect(screen.queryByRole('button', { name: /导出指标/ })).toBeNull()
    expect(container.querySelector('[data-metric-label]')?.textContent).toBe('Total Return')
  })

  it('exports its cards as a CSV named for the surface', () => {
    Object.defineProperty(URL, 'createObjectURL', { value: () => 'blob:metrics', configurable: true })
    Object.defineProperty(URL, 'revokeObjectURL', { value: () => undefined, configurable: true })
    const clicks: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicks.push(this.download)
    })

    render(<MetricCardGroups columns="grid-cols-2" groups={groups} exportName="quant-metrics.csv" />)
    fireEvent.click(screen.getByRole('button', { name: /导出指标 CSV/ }))

    expect(clicks).toEqual(['quant-metrics.csv'])
  })
})
