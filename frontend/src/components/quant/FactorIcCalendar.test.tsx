// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { FactorIcCalendar } from './FactorIcCalendar'

const cell = (month: string, ic: number | null) => ({ month, runs: ic === null ? 0 : 20, ic_mean: ic })
const year = (y: number, ic: number) => ({ year: y, runs: 240, ic_mean: ic, ic_positive_rate: 0.6, t_stat: 2.1, t_stat_nw: 1.4 })
const result = {
  tearsheets: {
    a: { factor_name: 'a', horizons: { '1': { ic_calendar: { yearly: [year(2024, 0.031)], monthly: [cell('2024-01', 0.02), cell('2024-02', null)] } } } },
  },
}

describe('FactorIcCalendar', () => {
  it('shows the latest sixty months as shaded cells and the years with their t-statistic', () => {
    const months = Array.from({ length: 65 }, (_, i) => cell(`20${String(10 + Math.floor(i / 12)).padStart(2, '0')}-${String((i % 12) + 1).padStart(2, '0')}`, 0.01))
    render(
      <FactorIcCalendar
        nameOf={(k) => (k === 'a' ? '因子甲' : k)}
        result={{ tearsheets: { a: { factor_name: 'a', horizons: { '1': { ic_calendar: { yearly: [year(2024, 0.031)], monthly: months } } } } } }}
      />
    )
    expect(screen.getAllByRole('row', { name: /^20\d\d-\d\d / })).toHaveLength(60)
    expect(screen.queryByRole('row', { name: '2010-01 0.0100' })).toBeNull()
    expect(screen.getByRole('row', { name: '2015-02 0.0100' })).toBeTruthy()
    expect(screen.getByRole('row', { name: /^2024 / }).textContent).toContain('0.0310 (1.40)')
  })

  it('states a dash where a factor has no IC and names the horizon it read', () => {
    render(<FactorIcCalendar result={result} nameOf={(k) => (k === 'a' ? '因子甲' : k)} />)
    expect(screen.getByRole('table', { name: '按月的 Rank IC · 周期 1d' })).toBeTruthy()
    expect(screen.getByRole('row', { name: '2024-02 —' })).toBeTruthy()
    expect(screen.getAllByRole('columnheader', { name: '因子甲' })).toHaveLength(2)
    expect(screen.getByRole('heading', { name: '按月与按年的 Rank IC' })).toBeTruthy()
    expect(screen.getByRole('combobox', { name: 'IC 周期' })).toBeTruthy()
    expect(screen.getByRole('table', { name: '按年的 Rank IC · 周期 1d' })).toBeTruthy()
  })

  it('shows nothing when the result states no calendar', () => {
    const { container } = render(<FactorIcCalendar result={{ tearsheets: {} }} />)
    expect(container.textContent).toBe('')
  })
})
