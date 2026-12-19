// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LineChart } from 'lucide-react'
import { PageHeader } from './PageHeader'

describe('PageHeader', () => {
  it('names the product line and states one page title with its description', () => {
    render(
      <PageHeader
        eyebrow="量化"
        title="量化研究"
        description="多策略、多因子的低频量化研究与模拟盘。"
        icon={LineChart}
      />,
    )

    const title = screen.getByRole('heading', { level: 1, name: '量化研究' })
    expect(title).toBeInTheDocument()
    expect(screen.getByText('量化')).toBeInTheDocument()
    expect(screen.getByText('多策略、多因子的低频量化研究与模拟盘。')).toBeInTheDocument()
  })
})
