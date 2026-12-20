// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { risk } from '@/lib/risk-api'
import { readRiskTags, RiskTagsEditor } from './RiskTagsEditor'

vi.mock('@/lib/risk-api', () => ({
  kindNames: { confirmed_assumption: '共同业务假设', historical_correlation: '历史相关', user_stress: '人为压力情景' },
  risk: { tags: vi.fn(), putTag: vi.fn(), removeTag: vi.fn() },
}))
it('rejects missing and malformed tag responses', () => {
  expect(readRiskTags(undefined)).toBeNull()
  expect(readRiskTags({})).toBeNull()
  expect(readRiskTags({items: [{}]})).toBeNull()
  expect(readRiskTags({items: [{tag:'x',label:'需求',kind:'confirmed_assumption',confirmed:0,version:1}]})).toEqual([{tag:'x',label:'需求',kind:'confirmed_assumption',confirmed:false,version:1}])
})
it('reports a failed background read without adding an alert', async () => {
  vi.mocked(risk.tags).mockRejectedValueOnce(new Error('offline'))
  render(<RiskTagsEditor thesisId="t" />)
  expect(await screen.findByText('无法读取风险标签，请稍后重试。')).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
})
it('handles an absent background response without throwing', async () => {
  vi.mocked(risk.tags).mockResolvedValueOnce(undefined as never)
  render(<RiskTagsEditor thesisId="t" />)
  expect(await screen.findByText('无法读取风险标签，请稍后重试。')).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
})
it('shows candidates and confirms them explicitly', async () => {
  const candidate = {tag:'demand',label:'需求',kind:'confirmed_assumption' as const,confirmed:false,version:1}
  vi.mocked(risk.tags).mockResolvedValue({items:[candidate]})
  vi.mocked(risk.putTag).mockResolvedValue({})
  render(<RiskTagsEditor thesisId="t" />)
  expect(await screen.findByText(/未确认/)).toBeTruthy()
  fireEvent.click(screen.getByText('确认'))
  await waitFor(() => expect(risk.putTag).toHaveBeenCalledWith('t', {...candidate,confirmed:true}))
})
