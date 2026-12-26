// @vitest-environment jsdom
import { render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { PlansReadOnlyNotice } from './PlansReadOnlyNotice'
import { research } from '@/lib/research-api'

const ws = vi.hoisted(() => ({ writable: true }))
vi.mock('@/lib/research-api', () => ({ research: { workspace: vi.fn(async () => ({ mode: 'shared', writable: ws.writable, workspace_id: null })) } }))

it('states the refusal once a read-only workspace is read, and nothing for a writable one', async () => {
  ws.writable = false
  try {
    const view = render(<PlansReadOnlyNotice />)
    expect(await screen.findByText('当前环境不保存个人记录：方案和策略实验不能新建，已有的研究报告不受影响。')).toBeInTheDocument()
    view.unmount()
    ws.writable = true
    const again = render(<PlansReadOnlyNotice />)
    await waitFor(() => expect(research.workspace).toHaveBeenCalledTimes(2))
    expect(screen.queryByText(/不保存个人记录/)).toBeNull()
  } finally { ws.writable = true }
})
