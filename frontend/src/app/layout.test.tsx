// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({
  usePathname: () => '/',
  useRouter: () => ({}),
}))

import RootLayout from './layout'

describe('site header', () => {
  it('states the brand as a word mark, so the page title is the one heading of level 1', () => {
    const { container } = render(
      <RootLayout>
        <h1>个股研究</h1>
      </RootLayout>,
    )

    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual([
      '个股研究',
    ])
    expect(screen.getByText('Stock Agent').tagName).not.toBe('H1')
    expect(container).toHaveTextContent('报告仅供研究参考')
  })
})

describe('skip link', () => {
  it('is the first thing Tab reaches and names the main content as its target', () => {
    const { container } = render(
      <RootLayout>
        <p>页面正文</p>
      </RootLayout>,
    )

    const skip = screen.getByRole('link', { name: '跳到主要内容' })
    expect(skip).toHaveAttribute('href', '#main')
    expect(container.querySelector('a')).toBe(skip)
    const main = screen.getByRole('main')
    expect(main).toHaveAttribute('id', 'main')
    expect(main).toHaveAttribute('tabindex', '-1')
    expect(main).toHaveTextContent('页面正文')
  })
})
