// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import PortfolioPage from './PortfolioPage'
import * as api from '@/lib/portfolio-api'

vi.mock('@/lib/portfolio-api', () => ({ portfolioRequest: vi.fn(), key: () => 'key' }))
const book = { id: 'one', name: '组合', kind: 'observation', version: 2, positions: [] }
const risk = { cash: '0.3', concentration: '0.17', volatility: null, correlation: null, risk_unavailable_reason: 'fewer_than_60_common_days', industry_weights: { tech: '0.4' }, largest_single_weight: '0.3', unclassified_share: '0', stress_impacts: [{ sector:'tech', impact:'-0.04' }], top_five_holdings: [] }
const preview = { scenario_id: 's', before: risk, after: { ...risk, cash:'0.2', industry_weights:{ tech:'0.5' }, stress_impacts:[{ sector:'tech', impact:'-0.05' }] }, coverage: { window_days:120, common_valid_days:59, missing_prices:[], unclassified:[], price_reason:null }, refusals:[] }

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.portfolioRequest).mockImplementation(async (path, method) => {
    if (method === 'DELETE') return undefined as never
    if (method === 'POST') return preview as never
    return (path === '/portfolios' ? { items:[book] } : book) as never
  })
})

it('shows sector, stress and cash changes, coverage, and cancels the preview', async () => {
  render(<PortfolioPage />)
  fireEvent.click(screen.getByRole('button', {name:'观察组合'}))
  fireEvent.click(await screen.findByRole('button', {name:'组合'}))
  fireEvent.click(await screen.findByRole('button', {name:'试算'}))
  expect(await screen.findByText('tech：40%')).toBeTruthy()
  expect(screen.getByText('tech：50%')).toBeTruthy()
  expect(screen.getByText('tech 压力影响：-4%')).toBeTruthy()
  expect(screen.getByText('tech 压力影响：-5%')).toBeTruthy()
  expect(screen.getByText(/共同有效收益日：59/)).toBeTruthy()
  expect(screen.getAllByText(/共同有效收益日不足/)).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', {name:'撤销'}))
  await waitFor(() => expect(screen.queryByText('试算结果')).toBeNull())
  expect(api.portfolioRequest).toHaveBeenCalledWith('/scenarios/s?expected_version=1&idempotency_key=key', 'DELETE')
})

it.each([
  ['insufficient_cash', '现金不足'],
  ['cross_currency', '币种不同'],
  ['weight_sum_above_one', '权重合计超过'],
])('shows an editable refusal for %s', async (code, message) => {
  vi.mocked(api.portfolioRequest).mockImplementation(async (path, method) => {
    if (method === 'POST') return { ...preview, before: null, after: null, scenario_id: null, refusals: [{code, field:'weight', message:code}] } as never
    return (path === '/portfolios' ? {items:[book]} : book) as never
  })
  render(<PortfolioPage />)
  fireEvent.click(screen.getByRole('button', {name:'观察组合'}))
  fireEvent.click(await screen.findByRole('button', {name:'组合'}))
  fireEvent.click(await screen.findByRole('button', {name:'试算'}))
  expect((await screen.findAllByText(new RegExp(message))).length).toBeGreaterThan(0)
  expect(screen.getByLabelText('权重（小数）')).toBeTruthy()
})
