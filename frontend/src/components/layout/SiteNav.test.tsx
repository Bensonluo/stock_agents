// @vitest-environment jsdom
import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const pathname = vi.hoisted(() => ({ value: '/' }))

vi.mock('next/navigation', () => ({
  usePathname: () => pathname.value,
  useRouter: () => ({}),
}))

import { SiteNav } from './SiteNav'

describe('SiteNav', () => {
  beforeEach(() => {
    pathname.value = '/'
  })

  it('lists the pages as one line, in the order of the three questions a reader brings', () => {
    render(<SiteNav />)

    const nav = screen.getByRole('navigation', { name: '主导航' })
    expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual([
      '工作台',
      '个股研究',
      '个股回测',
      '选股策略',
      '研究方案',
      '模拟盘',
      '我的组合',
      '我的跟踪',
      '复盘',
      '历史记录',
    ])
    // One research workbench: the pages are not split into technology groups.
    expect(within(nav).queryAllByRole('group')).toHaveLength(0)
    expect(within(nav).queryByRole('link', { name: '运行监控' })).not.toBeInTheDocument()
  })

  it('marks the page the reader is on', () => {
    for (const [path, name] of [
      ['/quant', '选股策略'],
      ['/paper', '模拟盘'],
      ['/backtest', '个股回测'],
    ] as const) {
      pathname.value = path
      const { unmount } = render(<SiteNav />)
      // A page behind 更多 is listed once, a page on the tab bar twice: top line and tab bar.
      expect(screen.getAllByRole('link', { name }).length).toBeGreaterThan(0)
      for (const link of screen.getAllByRole('link', { name })) {
        expect(link).toHaveAttribute('aria-current', 'page')
      }
      unmount()
    }
  })

  it('keeps four pages and 更多 a thumb away on a phone, the rest behind 更多', () => {
    render(<SiteNav />)

    const bar = screen.getByRole('navigation', { name: '手机导航' })
    expect(within(bar).getAllByRole('link').map((link) => link.textContent)).toEqual([
      '工作台',
      '个股研究',
      '选股策略',
      '模拟盘',
    ])

    const more = within(bar).getByRole('button', { name: '更多页面' })
    expect(more).toHaveAttribute('aria-expanded', 'false')
    expect(within(bar).queryByRole('link', { name: '历史记录' })).not.toBeInTheDocument()

    fireEvent.click(more)
    expect(more).toHaveAttribute('aria-expanded', 'true')
    expect(within(bar).getByRole('link', { name: '历史记录' })).toBeInTheDocument()
    expect(within(bar).getByRole('link', { name: '复盘' })).toBeInTheDocument()
  })

  it('marks 更多 as the page the reader is on when a page behind it is open', () => {
    pathname.value = '/reviews'
    render(<SiteNav />)

    expect(screen.getByRole('button', { name: '更多页面' })).toHaveClass('text-blue-700')
  })
})
