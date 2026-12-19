// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { QuantCatalog } from '@/lib/quant-api'

const mockCatalog: QuantCatalog = {
  factors: [{ name: 'momentum_6_1', family: 'momentum', min_bars: 126, description: '6-1 month momentum' }],
  strategies: [{ id: 'defensive', name: 'Defensive Risk Parity / HRP', family: 'defensive', description: 'HRP sleeve' }],
  allocation_methods: ['risk_parity'],
  universes: {},
}

const mocks = vi.hoisted(() => ({ getCatalog: vi.fn(), listAccounts: vi.fn() }))

vi.mock('@/lib/quant-api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/quant-api')>()
  return { ...actual, QUANT_API: { ...actual.QUANT_API, ...mocks } }
})

import PaperPage from './page'

describe('模拟盘 page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getCatalog.mockResolvedValue(mockCatalog)
    mocks.listAccounts.mockResolvedValue({ accounts: [] })
  })

  it('states the question it answers, keeps the disclaimer and holds no strategy tabs', async () => {
    render(<PaperPage />)

    expect(screen.getByRole('heading', { level: 1, name: '模拟盘' })).toBeInTheDocument()
    expect(screen.getByText(/不构成投资建议/)).toBeInTheDocument()
    expect(screen.queryAllByRole('tab')).toHaveLength(0)
    expect(await screen.findByText(/还没有模拟盘账户/)).toBeInTheDocument()
  })

  it('surfaces a catalog failure and retries on demand', async () => {
    mocks.getCatalog.mockRejectedValueOnce(new Error('backend offline'))
    render(<PaperPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('backend offline')
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(await screen.findByText(/还没有模拟盘账户/)).toBeInTheDocument()
    expect(mocks.getCatalog).toHaveBeenCalledTimes(2)
  })
})
