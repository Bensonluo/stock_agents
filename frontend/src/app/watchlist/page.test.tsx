// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import WatchlistPage from './page'

it('names the page and explains why shared-mode records are hidden', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ mode: 'shared', writable: false, workspace_id: null }) }))
  render(<WatchlistPage />)
  expect(screen.getByRole('heading', { level: 1, name: '我的跟踪' })).toBeInTheDocument()
  expect(await screen.findByText(/个人写入在共享环境关闭/)).toBeInTheDocument()
  expect(screen.queryByText('创建档案')).not.toBeInTheDocument()
  vi.unstubAllGlobals()
})
