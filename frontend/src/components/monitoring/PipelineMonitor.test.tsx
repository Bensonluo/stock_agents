// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PipelineMonitor } from './PipelineMonitor'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const monitorCall = (input: RequestInfo | URL) => String(input).includes('/monitor/workflow/')

describe('PipelineMonitor', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('explains a run whose progress is gone, links to its report and stops asking', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (monitorCall(input)) return new Response('{}', { status: 404 })
      return new Response('{}', { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<PipelineMonitor threadId="workflow-abc" />)

    expect(await screen.findByText(/进度已经不在了/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '查看报告' })).toHaveAttribute(
      'href',
      '/result?thread_id=workflow-abc',
    )
    expect(screen.getByRole('button', { name: '返回工作台' })).toBeInTheDocument()
    expect(screen.queryByText('等待中')).toBeNull()

    const asked = fetchMock.mock.calls.filter(([input]) => monitorCall(input as RequestInfo)).length
    await new Promise((resolve) => setTimeout(resolve, 1200))
    const askedLater = fetchMock.mock.calls.filter(([input]) => monitorCall(input as RequestInfo)).length
    expect(askedLater).toBe(asked)
  })
})
