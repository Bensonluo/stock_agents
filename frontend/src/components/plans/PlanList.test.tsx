// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { PlanList } from './PlanList'
import { plansApi } from '@/lib/plans-api'

vi.mock('@/lib/plans-api', () => ({ plansApi: { list: vi.fn() } }))

const ws = vi.hoisted(() => ({ writable: true }))
vi.mock('@/lib/research-api', () => ({ research: { workspace: vi.fn(async () => ({ mode: 'shared', writable: ws.writable, workspace_id: null })) } }))

it('links the empty plan list to the selection page', async () => {
  vi.mocked(plansApi.list).mockResolvedValue({ items: [] } as Awaited<ReturnType<typeof plansApi.list>>)
  render(<PlanList />)
  expect(await screen.findByText('暂无方案。')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: '去选股策略' })).toHaveAttribute('href', '/quant')
})

it('carries no invitation to add a plan in a read-only workspace', async () => {
  ws.writable = false
  try {
    vi.mocked(plansApi.list).mockResolvedValue({ items: [] } as Awaited<ReturnType<typeof plansApi.list>>)
    const view = render(<PlanList />)
    expect(await screen.findByText('当前环境不保存个人记录，这里不会出现方案。')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '去选股策略' })).toBeNull()
    view.unmount()
  } finally { ws.writable = true }
})
