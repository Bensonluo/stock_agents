// @vitest-environment jsdom
import { useEffect } from 'react'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { getDataSourceHealth } = vi.hoisted(() => ({ getDataSourceHealth: vi.fn() }))
vi.mock('@/lib/utils', async (original) => ({
  ...(await original<typeof import('@/lib/utils')>()),
  API: { getDataSourceHealth },
}))

import { useDataSourceHealth } from './useDataSourceHealth'
import { DataSourceHealthPanel } from './DataSourceHealthPanel'

function Harness() {
  const { health, failure, fetchHealth } = useDataSourceHealth()
  // The pages that use the hook start the first load themselves.
  useEffect(() => {
    fetchHealth()
  }, [fetchHealth])
  return (
    <>
      <button type="button" onClick={fetchHealth}>
        reload
      </button>
      <DataSourceHealthPanel health={health} failure={health ? null : failure} onRetry={fetchHealth} />
    </>
  )
}

const flush = async () => {
  await act(async () => {
    await Promise.resolve()
  })
}

afterEach(() => {
  cleanup()
  getDataSourceHealth.mockReset()
})

describe('data source health when the request fails', () => {
  it('says the load failed instead of reading as an empty record, and retries', async () => {
    getDataSourceHealth.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    getDataSourceHealth.mockResolvedValueOnce({ providers: {}, generated_at: '2026-12-26T04:00:00Z' })
    render(<Harness />)
    await flush()

    expect(screen.getByRole('alert').textContent).toMatch('连接不上后端服务')
    expect(screen.queryByText('暂无记录')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    await flush()

    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('暂无记录')).toBeTruthy()
  })

  it('keeps a snapshot it already holds when a later poll fails', async () => {
    const snapshot = { providers: { yfinance: { ok: 3, fallback: 0, fail: 0 } }, generated_at: 'x' }
    getDataSourceHealth.mockResolvedValueOnce(snapshot)
    render(<Harness />)
    await flush()
    expect(screen.getByText('1 个源')).toBeTruthy()

    getDataSourceHealth.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    fireEvent.click(screen.getByRole('button', { name: 'reload' }))
    await flush()

    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('1 个源')).toBeTruthy()
  })
})
