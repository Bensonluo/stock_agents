// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { QUANT_API, type OMSAccount, type QuantCatalog } from '@/lib/quant-api'
import { PaperOMSPanel } from './PaperOMSPanel'

vi.mock('./PaperAutomationCard', () => ({ PaperAutomationCard: () => null }))
vi.mock('./PaperPerformanceCard', () => ({ PaperPerformanceCard: () => null }))

const catalog: QuantCatalog = { factors: [], strategies: [], allocation_methods: ['risk_parity'], universes: {} }
const account = (id: string): OMSAccount => ({
  account_id: id, name: id, market: 'cn', initial_cash: 10000, cash: 10000,
  equity: 10000, peak_equity: 10000, drawdown: 0, kill_switch_active: false, positions: [],
})

afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState({}, '', '/') })

it('selects the account named by the address rather than the first account', async () => {
  const accounts = [account('first'), account('bound')]
  window.history.replaceState({}, '', '/paper?account_id=bound')
  vi.spyOn(QUANT_API, 'listAccounts').mockResolvedValue({ accounts })
  const detail = vi.spyOn(QUANT_API, 'getAccountDetail').mockImplementation(async (id) => ({
    account: accounts.find((item) => item.account_id === id)!, orders: [], fills: [], nav_history: [], mandate: null,
  }))
  render(<PaperOMSPanel catalog={catalog} />)
  await waitFor(() => expect(detail).toHaveBeenCalledWith('bound'))
  expect(screen.getByRole('button', { name: /bound/ }).getAttribute('aria-pressed')).toBe('true')
})
