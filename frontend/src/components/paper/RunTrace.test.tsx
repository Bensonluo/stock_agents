// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { TraceTimeline } from './RunTrace'

describe('运行追溯', () => {
  it('shows the cycle stages and pause permissions', () => {
    render(<TraceTimeline traces={[{ cycle_date: '2026-12-01', kind: 'automatic', status: 'paused', rerun_count: 1, data_cutoff: '2026-11-30', signal_cutoff_at: null, target: { A: '0.5' }, constrained_target: { A: '0.4' }, intended_orders: [], rejects: [], fills: [], close_marks: [], manual_interventions: [] }]} />)
    expect(screen.getByText('仍按收盘估值；允许手动调仓，不允许自动调仓')).toBeTruthy()
    expect(screen.getByText(/信号截止：2026-11-30/)).toBeTruthy()
    expect(screen.getByText(/约束后目标/)).toBeTruthy()
    expect(screen.getByText(/模拟成交/)).toBeTruthy()
    expect(screen.getByText(/^收盘估值/)).toBeTruthy()
    expect(screen.getByText(/手动干预/)).toBeTruthy()
  })
})
