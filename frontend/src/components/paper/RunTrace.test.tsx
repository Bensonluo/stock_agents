// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { TraceTimeline, RunTrace } from './RunTrace'
import { fetchTraces, type RunTraceRecord } from '@/lib/trace-api'

vi.mock('@/lib/trace-api', () => ({ fetchTraces: vi.fn() }))
const fetchMock = vi.mocked(fetchTraces)

const trace = (date: string): RunTraceRecord => ({
  cycle_date: date, kind: 'automatic', status: 'completed', rerun_count: 0, data_cutoff: null,
  signal_cutoff_at: null, target: { A: '0.5' }, constrained_target: {}, intended_orders: [],
  rejects: [], fills: [], close_marks: [], manual_interventions: [],
})

describe('运行追溯', () => {
  it('shows the cycle stages and pause permissions', () => {
    render(<TraceTimeline traces={[{ ...trace('2026-12-01'), status: 'paused', rerun_count: 1, data_cutoff: '2026-11-30', constrained_target: { A: '0.4' } }]} />)
    expect(screen.getByText('仍按收盘估值；允许手动调仓，不允许自动调仓')).toBeTruthy()
    expect(screen.getByText('信号截止：2026-11-30')).toBeTruthy()
    // A stage states how many entries it holds; the record behind it opens on request.
    expect(screen.getByText('目标：1 项')).toBeTruthy()
    expect(screen.getByText('约束后目标：1 项')).toBeTruthy()
    expect(screen.getByText('模拟成交：无')).toBeTruthy()
    expect(screen.getByText('收盘估值：无')).toBeTruthy()
    expect(screen.getByText('手动干预：无')).toBeTruthy()
    expect(screen.getByText('2026-12-01 · 自动运行 · 重跑 1 次')).toBeTruthy()
  })

  it('lists the first twenty runs and unfolds the rest on request', () => {
    render(<TraceTimeline traces={Array.from({ length: 23 }, (_, i) => trace(`2026-11-${String(i + 1).padStart(2, '0')}`))} />)
    expect(screen.getByText('2026-11-20 · 自动运行 · 重跑 0 次')).toBeTruthy()
    expect(screen.queryByText('2026-11-21 · 自动运行 · 重跑 0 次')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '显示其余 3 次' }))
    expect(screen.getByText('2026-11-23 · 自动运行 · 重跑 0 次')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /显示其余/ })).toBeNull()
  })

  it('reads before it states an empty history', async () => {
    let resolve: (v: { traces: RunTraceRecord[] }) => void = () => {}
    fetchMock.mockReturnValueOnce(new Promise((r) => { resolve = r }))
    render(<RunTrace accountId="a1" />)
    expect(screen.getByRole('status').textContent).toBe('正在读取…')
    expect(screen.queryByText('暂无运行记录')).toBeNull()
    resolve({ traces: [] })
    await screen.findByText('暂无运行记录')
  })

  it('states a failed read with its cause and retries', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValueOnce({ traces: [trace('2026-12-02')] })
    render(<RunTrace accountId="a1" />)
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.queryByText('暂无运行记录')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /重试/ }))
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
    expect(screen.getByText('2026-12-02 · 自动运行 · 重跑 0 次')).toBeTruthy()
    expect(fetchMock).toHaveBeenLastCalledWith('a1')
  })
})
