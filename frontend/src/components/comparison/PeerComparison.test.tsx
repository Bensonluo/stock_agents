// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { PeerComparison } from './PeerComparison'

function report() {
  const index = Object.fromEntries(
    ['A', 'B', 'C', 'D', 'E', 'F', '00700'].map((s) => [
      s,
      ['roe', 'revenue_growth', 'pe_ratio', 'volatility_annualized'].map((name) => ({
        metric_id: s + '.domain.' + name + '.2026-10-12',
        name,
        as_of: '2026-10-12',
        source: 'synthetic',
        source_ref: s + '-filing',
        value: s === 'A' ? 0 : 0.21,
        unit: name === 'pe_ratio' ? 'multiple' : 'ratio',
        quality: 'verified',
        params: { basis: 'annual', currency: 'USD', period: 'Q3', window: 90 },
      })),
    ]),
  )
  return { sections: { evidence_index: index } }
}
it('offers up to five peers and a single-company path without truncating', () => {
  render(<PeerComparison report={report()} />)
  fireEvent.click(screen.getByText(/同市场公司/))
  const choices = screen.getAllByRole('checkbox')
  expect(screen.getAllByText('0%')).toHaveLength(3)
  expect(screen.getAllByText('A-filing', { exact: false })).toHaveLength(4)
  fireEvent.click(choices[6])
  expect(screen.getByRole('alert')).toHaveTextContent('同一市场')
  for (const input of choices.slice(2, 6)) fireEvent.click(input)
  expect(screen.getByRole('alert')).toHaveTextContent('最多对照 5 家')
  expect(choices[5]).not.toBeChecked()
  for (const input of choices.slice(1, 5)) fireEvent.click(input)
  expect(screen.getByText(/单家公司/)).toBeVisible()
})
it('explains incompatible risk windows, valuation, periods and currencies and rejects cross-symbol citations', () => {
  const data = report()
  const b = data.sections.evidence_index.B
  b[0].params.period = 'Q2'
  b[1].metric_id = 'A.domain.revenue_growth.2026-10-12'
  b[2].params.basis = 'forward'
  b[2].params.currency = 'CNY'
  b[3].params.window = 5
  render(<PeerComparison report={data} />)
  fireEvent.click(screen.getByText(/同市场公司/))
  for (const reason of ['风险窗口不同', '报告期不同', '币种不一致', '计算口径不同', '出处或标的不符'])
    expect(screen.getByText(reason, { exact: false })).toBeVisible()
})
