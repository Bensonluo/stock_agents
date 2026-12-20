// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { StrategyExperiment } from './StrategyExperiment'
import { experimentApi } from '@/lib/strategy-experiment-api'

vi.mock('@/lib/strategy-experiment-api', () => ({ experimentApi: { plan: vi.fn(), start: vi.fn(), get: vi.fn(), cancel: vi.fn() } }))
const plan = { idea: '管理质量', strategy: 'cross_sectional', universe: ['A'], qualitative: ['管理质量'], whitelist: { selection_buffer: { min: 0, max: 1 } }, target: '对照收益', control: {}, visible_data: {}, cost_assumptions: {}, metrics: ['total_return'], held_out_segment: {}, param_sets: [{}, { selection_buffer: 0.5 }], parallel: 1, budget: { param_sets: 2, parallel: 1, seconds: 120 } }
const run = { id: 'r', version: 1, status: 'running', stop_reason: null, used: { param_sets: 1 }, evidence: {}, result: null }

describe('策略实验', () => {
  beforeEach(() => { vi.clearAllMocks(); vi.mocked(experimentApi.plan).mockResolvedValue(plan); vi.mocked(experimentApi.start).mockResolvedValue(run); vi.mocked(experimentApi.cancel).mockResolvedValue({ ...run, status: 'cancelled' }) })
  it('shows the mapping and budget before confirmation and can cancel', async () => {
    render(<StrategyExperiment />)
    fireEvent.change(screen.getByLabelText('想法'), { target: { value: '管理质量' } })
    fireEvent.click(screen.getByText('查看映射和计划'))
    await screen.findByText('定性条件（不参与计算）')
    expect(screen.getByText(/预算：2 组/)).toBeTruthy()
    expect(screen.getAllByText(/selection_buffer/).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByLabelText('确认定性条件不参与计算'))
    fireEvent.click(screen.getByLabelText('确认实验计划'))
    fireEvent.click(screen.getByText('确认并运行'))
    fireEvent.click(await screen.findByText('取消实验'))
    await waitFor(() => expect(experimentApi.cancel).toHaveBeenCalledWith(run))
  })
  it('refuses a ninth set before requesting a plan', () => {
    render(<StrategyExperiment />)
    fireEvent.change(screen.getByLabelText('选股缓冲参数（逗号分隔）'), { target: { value: '0,1,2,3,4,5,6,7,8' } })
    fireEvent.click(screen.getByText('查看映射和计划'))
    expect(screen.getByRole('alert').textContent).toContain('9 组')
    expect(experimentApi.plan).not.toHaveBeenCalled()
  })
})
