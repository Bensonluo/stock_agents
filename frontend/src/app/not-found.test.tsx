// @vitest-environment jsdom
import type { ReactNode } from 'react'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/link', () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}))

import NotFound from './not-found'

describe('not-found page', () => {
  it('says in Chinese that the page is missing and offers the way back, as the page heading', () => {
    render(<NotFound />)

    const heading = screen.getByRole('heading', { level: 1 })
    expect(heading).toHaveTextContent('找不到这个页面')
    expect(screen.getByText(/之前的分析可以从历史记录里重新打开/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '返回工作台' })).toHaveAttribute('href', '/')
    expect(screen.getByRole('link', { name: '查看历史记录' })).toHaveAttribute('href', '/history')
    expect(document.title).toBe('页面不存在 · Stock Agent')
  })
})
