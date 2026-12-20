// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import TrackingPage from './page'

vi.mock('next/navigation', () => ({ useParams: () => ({ id: 'watch-1' }) }))
it('hides tracking details in shared mode', async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ mode: 'shared', writable: false, workspace_id: null }) })
  vi.stubGlobal('fetch', fetcher)
  render(<TrackingPage />)
  expect(screen.getByRole('heading', { level: 1, name: '跟踪详情' })).toBeInTheDocument()
  expect(await screen.findByText(/个人写入在共享环境关闭/)).toBeInTheDocument()
  expect(fetcher).toHaveBeenCalledTimes(1)
  vi.unstubAllGlobals()
})
