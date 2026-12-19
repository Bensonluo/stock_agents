// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { QuantCatalog } from '@/lib/quant-api'

const mockCatalog: QuantCatalog = {
  factors: [{ name: 'momentum_6_1', family: 'momentum', min_bars: 126, description: '6-1 month momentum' }],
  strategies: [{ id: 'defensive', name: 'Defensive Risk Parity / HRP', family: 'defensive', description: 'HRP sleeve' }],
  allocation_methods: ['risk_parity'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '12 liquid US equities',
      benchmark: '^GSPC',
      symbols: ['AAPL'],
      sectors: { AAPL: 'Technology' },
    },
  },
}

const mocks = vi.hoisted(() => ({
  getCatalog: vi.fn(),
  listAccounts: vi.fn(),
}))

vi.mock('@/lib/quant-api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/quant-api')>()
  return {
    ...actual,
    QUANT_API: {
      ...actual.QUANT_API,
      ...mocks,
    },
  }
})

import QuantWorkbenchPage from './page'

describe('选股策略 page shell', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // The default tab mounts the backtest form only; the OMS tab fetches lazily when opened.
    mocks.listAccounts.mockResolvedValue({ accounts: [] })
  })

  it('states the question it answers and holds the three steps of checking a selection method', async () => {
    mocks.getCatalog.mockResolvedValue(mockCatalog)
    render(<QuantWorkbenchPage />)

    expect(screen.getByRole('heading', { level: 1, name: '选股策略' })).toBeInTheDocument()
    expect(screen.getByText(/不构成投资建议/)).toBeInTheDocument()
    expect(await screen.findByRole('tab', { name: '组合回测' })).toBeInTheDocument()
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual([
      '因子检验',
      '组合回测',
      '滚动前推检验',
    ])
    expect(mocks.getCatalog).toHaveBeenCalledTimes(1)
  })

  it('surfaces a catalog failure and retries on demand', async () => {
    mocks.getCatalog.mockRejectedValueOnce(new Error('backend offline'))
    render(<QuantWorkbenchPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('backend offline')
    expect(screen.queryAllByRole('tab')).toHaveLength(0)

    mocks.getCatalog.mockResolvedValue(mockCatalog)
    fireEvent.click(screen.getByRole('button', { name: '重试' }))

    expect(await screen.findByRole('tab', { name: '组合回测' })).toBeInTheDocument()
    expect(mocks.getCatalog).toHaveBeenCalledTimes(2)
  })
})
