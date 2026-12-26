// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  getHealth: vi.fn(),
  getCircuitBreakers: vi.fn(),
  getRetryStats: vi.fn(),
  getTimeoutStats: vi.fn(),
}))
vi.mock('@/lib/utils', async (original) => ({
  ...(await original<typeof import('@/lib/utils')>()),
  API: api,
}))

import { AgentHealthPanel } from './AgentHealthPanel'

const flush = async () => {
  await act(async () => {
    await Promise.resolve()
  })
}

afterEach(() => {
  cleanup()
  Object.values(api).forEach((fn) => fn.mockReset())
})

describe('agent health panel when the request fails', () => {
  it('says so and offers a retry, then reads the snapshot', async () => {
    api.getHealth.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    api.getHealth.mockResolvedValue({
      total_agents: 1,
      total_executions: 0,
      overall_success_rate: 0,
      avg_health_score: 0,
      unhealthy_agents: [],
      agents_health: {},
      active_alerts: [],
    })
    api.getCircuitBreakers.mockResolvedValue({})
    api.getRetryStats.mockResolvedValue({ total_retries: 0, successful_retries: 0 })
    api.getTimeoutStats.mockResolvedValue({})
    const { container } = render(<AgentHealthPanel />)
    await flush()

    const alert = screen.getByRole('alert')
    expect(alert.textContent).toMatch('连接不上后端服务')
    expect(container.textContent).not.toMatch('暂无数据')

    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    await flush()

    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('1 个智能体')).toBeTruthy()
  })
})

describe('agent health panel before any agent has run', () => {
  const idle = { total_agents: 0, total_executions: 0, overall_success_rate: 0, avg_health_score: 0, unhealthy_agents: [], agents_health: {}, active_alerts: [] }

  it('says nothing has run instead of four empty readings', async () => {
    api.getHealth.mockResolvedValue(idle)
    api.getCircuitBreakers.mockResolvedValue({})
    api.getRetryStats.mockResolvedValue({ total_retries: 0, successful_retries: 0 })
    api.getTimeoutStats.mockResolvedValue({})
    render(<AgentHealthPanel />)
    await flush()

    expect(screen.getByText(/还没有智能体运行过/)).toBeTruthy()
    expect(screen.queryByText('平均健康分')).toBeNull()
  })

  it('keeps the readings once an agent has run', async () => {
    api.getHealth.mockResolvedValue({ ...idle, total_executions: 3, agents_health: { data: 95 } })
    api.getCircuitBreakers.mockResolvedValue({})
    api.getRetryStats.mockResolvedValue({ total_retries: 0, successful_retries: 0 })
    api.getTimeoutStats.mockResolvedValue({})
    render(<AgentHealthPanel />)
    await flush()

    expect(screen.getByText('平均健康分')).toBeTruthy()
    expect(screen.queryByText(/还没有智能体运行过/)).toBeNull()
  })
})
