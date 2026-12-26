// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { StrategyExperiment } from './StrategyExperiment'
import { experimentApi } from '@/lib/strategy-experiment-api'

const ws = vi.hoisted(() => ({ writable: true }))
vi.mock('@/lib/research-api', () => ({ research: { workspace: vi.fn(async () => ({ mode: 'shared', writable: ws.writable, workspace_id: null })) } }))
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
    expect(screen.getByText(/选股缓冲：下限：0；上限：1/)).toBeTruthy()
    fireEvent.click(screen.getByLabelText('确认定性条件不参与计算'))
    fireEvent.click(screen.getByLabelText('确认实验计划'))
    fireEvent.click(screen.getByText('确认并运行'))
    fireEvent.click(await screen.findByText('取消实验'))
    await waitFor(() => expect(experimentApi.cancel).toHaveBeenCalledWith(run))
  })
  it('names each strategy from the catalog instead of leaving a bare key', async () => {
    const catalog = { factors: [], allocation_methods: [], universes: {}, strategies: [{ id: 'cross_sectional', name: 'Cross-Sectional Multi-Factor', name_zh: '横截面多因子', family: 'f', description: 'd' }] }
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => catalog })))
    render(<StrategyExperiment />)
    const select = await screen.findByRole('combobox', { name: '策略' })
    expect(select.textContent).toContain('横截面多因子（cross_sectional）')
    expect((select as HTMLSelectElement).value).toBe('cross_sectional')
    fireEvent.click(screen.getByText('查看映射和计划'))
    await waitFor(() => expect(screen.getByText('策略：横截面多因子；股票池：A')).toBeTruthy())
    vi.unstubAllGlobals()
  })
  it('reads a buffer list typed with a full-width comma as two sets', async () => {
    render(<StrategyExperiment />)
    fireEvent.change(screen.getByLabelText('想法'), { target: { value: '管理质量' } })
    fireEvent.change(screen.getByLabelText('选股缓冲参数（逗号或顿号分隔）'), { target: { value: '0.1，0.2' } })
    fireEvent.click(screen.getByText('查看映射和计划'))
    await waitFor(() => expect(experimentApi.plan).toHaveBeenCalledOnce())
    const request = vi.mocked(experimentApi.plan).mock.calls[0]?.[2] as { param_sets: unknown }
    expect(request.param_sets).toEqual([{ selection_buffer: 0.1 }, { selection_buffer: 0.2 }])
  })
  it('says where the experiment number comes from', () => {
    render(<StrategyExperiment />)
    const field = screen.getByLabelText('已有实验编号')
    expect(field.getAttribute('aria-describedby')).toBe('exp-archive-hint')
    expect(screen.getByText('研究方案回测后生成，在方案详情里查看。')).toBeTruthy()
  })
  it('refuses a ninth set before requesting a plan', () => {
    render(<StrategyExperiment />)
    fireEvent.change(screen.getByLabelText('选股缓冲参数（逗号或顿号分隔）'), { target: { value: '0,1,2,3,4,5,6,7,8' } })
    fireEvent.click(screen.getByText('查看映射和计划'))
    expect(screen.getByRole('alert').textContent).toContain('9 组')
    expect(experimentApi.plan).not.toHaveBeenCalled()
  })

  it('states the plan and the run in words rather than raw records', async () => {
    render(<StrategyExperiment />)
    fireEvent.change(screen.getByLabelText('想法'), { target: { value: '管理质量' } })
    fireEvent.click(screen.getByText('查看映射和计划'))
    expect(await screen.findByText(/对照：无/)).toBeTruthy()
    expect(screen.getByText(/参数组：1\. 无；2\. 选股缓冲：0\.5/)).toBeTruthy()
    for (const name of [/确认定性条件不参与计算/, /确认实验计划/]) fireEvent.click(screen.getByLabelText(name))
    fireEvent.click(screen.getByRole('button', { name: /确认并运行/ }))
    expect(await screen.findByText(/状态：运行中；/)).toBeTruthy()
    expect(screen.queryByText(/^{/)).toBeNull()
  })

  it('states a stopped run and why in words', async () => {
    vi.mocked(experimentApi.start).mockResolvedValue({ ...run, status: 'timed_out', stop_reason: 'timeout', used: {} })
    render(<StrategyExperiment />)
    fireEvent.change(screen.getByLabelText('想法'), { target: { value: '管理质量' } })
    fireEvent.click(screen.getByText('查看映射和计划'))
    await screen.findByText('定性条件（不参与计算）')
    fireEvent.click(screen.getByLabelText('确认定性条件不参与计算'))
    fireEvent.click(screen.getByLabelText('确认实验计划'))
    fireEvent.click(screen.getByText('确认并运行'))
    expect(await screen.findByText(/状态：已超时；.*停止原因：超时/)).toBeTruthy()
  })
})

describe('a read-only workspace', () => {
  it('closes the experiment form', async () => {
    ws.writable = false
    try {
      const view = render(<StrategyExperiment />)
      await waitFor(() => expect(screen.queryByLabelText('想法')).toBeNull())
      expect(screen.queryByRole('region', { name: '策略实验' })).toBeNull()
      view.unmount()
    } finally { ws.writable = true }
  })
})
