// @vitest-environment jsdom
import { fireEvent, render, screen, cleanup } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ReactReport } from '@/components/result/ReactReport'
import { PipelineResultPage } from '@/components/result/PipelineResultPage'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))
const workspace = { mode: 'single', writable: true, workspace_id: 'local' }
const prefill = { statement: '候选理由', counter_evidence: ['反例'], conditions: [], source: { thread_id: 'react-1', action: null, observed_at: null, formula_version: null } }
const response = (body: unknown, status = 200) => ({ ok: status === 200, status, json: async () => body })
afterEach(() => { cleanup(); vi.unstubAllGlobals() })
it('opens the prefilled dialog from the agent recommendation', async () => {
  const fetcher = vi.fn().mockImplementation((url: string) => Promise.resolve(response(url.endsWith('/workspace') ? workspace : prefill)))
  vi.stubGlobal('fetch', fetcher)
  render(<ReactReport answer="" threadId="react-1" symbols={['600000']} report={{ sections: { recommendations: { by_symbol: { '600000': { action: 'hold' } } } } }} />)
  const button = await screen.findByRole('button', { name: '关注这条判断' })
  await vi.waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  expect(await screen.findByDisplayValue('候选理由')).toBeInTheDocument()
  expect(screen.getByText('反例')).toBeInTheDocument()
  expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({ thread_id: 'react-1', symbol: '600000' })
})
it('opens the prefilled dialog from a pipeline recommendation', async () => {
  const fetcher = vi.fn().mockImplementation((url: string) => Promise.resolve(response(url.includes('/analysis/result/') ? { symbols: ['600000'], decision: { decisions: { '600000': { action: 'hold' } } } } : url.endsWith('/workspace') ? workspace : prefill)))
  vi.stubGlobal('fetch', fetcher)
  render(<PipelineResultPage threadId="workflow-1" />)
  const button = await screen.findByRole('button', { name: '关注这条判断' })
  await vi.waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  expect(await screen.findByDisplayValue('候选理由')).toBeInTheDocument()
  expect(screen.getByText('反例')).toBeInTheDocument()
})
