// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { RecordRows } from './RecordRows'

describe('RecordRows', () => {
  it('lists each field of a record on its own row with the value read in words', () => {
    render(<RecordRows value={{ total_return: 0.1, sharpe: 1.2, range: ['2025-01-02', '2026-01-02'] }} />)
    for (const row of ['总收益：0.1', '夏普比率：1.2', '起止日期：2025-01-02 至 2026-01-02']) {
      const [name, reading] = row.split('：')
      expect(screen.getByText(name, { selector: 'dt' }).nextElementSibling?.textContent).toBe(reading)
    }
  })
  it('sets a list of sentences as lines and states an empty record in the words given', () => {
    const { unmount } = render(<RecordRows value={['不含交易成本', '只用日线']} />)
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['不含交易成本', '只用日线'])
    unmount()
    render(<RecordRows value={null} empty="本版尚无回测结果" />)
    expect(screen.getByText('本版尚无回测结果')).toBeTruthy()
  })
  it('reads the metrics of a version with their card names and shares as percents', () => {
    render(<RecordRows metrics value={{ total_return: 0.1234, max_drawdown: -0.2, upside_capture: 0.9, sharpe: 1.2, some_unlisted: 0.5 }} />)
    const row = (name: string) => screen.getByText(name, { selector: 'dt' }).nextElementSibling?.textContent
    expect(row('总收益')).toBe('12.3%')
    expect(row('最大回撤')).toBe('-20.0%')
    expect(row('上行捕获')).toBe('90.0%')
    expect(row('夏普比率')).toBe('1.2')
    expect(row('some_unlisted')).toBe('0.5')
  })
})
