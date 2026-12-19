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
