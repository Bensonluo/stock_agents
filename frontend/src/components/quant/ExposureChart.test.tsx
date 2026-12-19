// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ExposureChart } from './ExposureChart'

const points = Array.from({ length: 5 }, (_, i) => ({ date: `2024-01-0${i + 2}`, equity: 100, cash: i * 10 }))

describe('ExposureChart', () => {
  it('states the mean and the lowest invested share beside the chart', () => {
    const { container } = render(<ExposureChart points={points} />)
    expect(screen.getByRole('heading', { name: 'Invested Share' })).toBeTruthy()
    expect(container.textContent).toContain('平均 80.0%')
    expect(container.textContent).toContain('最低 60.0%(2024-01-06)')
    // ResponsiveContainer draws nothing in jsdom, which gives it no size; the note is what is read here.
  })

  it('states the share held before the first target, when the run names one', () => {
    const withCash = points.map((p, i) => ({ ...p, cash: i < 2 ? 100 : 30 }))
    const { container } = render(<ExposureChart points={withCash} firstTargetDate={points[2].date} />)
    expect(container.textContent).toContain('首个目标 2024-01-04 之前的 2 根 bar 全是现金')
    expect(container.textContent).toContain('之后平均 70.0%')
    const { container: without } = render(<ExposureChart points={points} />)
    expect(without.textContent).not.toContain('首个目标')
  })

  it('says so instead of drawing an empty chart when no mark states its cash', () => {
    const { container } = render(<ExposureChart points={[{ date: '2024-01-02', equity: 100 }]} />)
    expect(container.textContent).toBe('这条曲线没有陈述每根 bar 的现金,不画仓位占比')
    expect(container.querySelector('svg')).toBeNull()
  })
})
