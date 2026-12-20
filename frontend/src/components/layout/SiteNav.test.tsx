// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

const pathname = vi.hoisted(() => ({ value: '/' }))

vi.mock('next/navigation', () => ({
  usePathname: () => pathname.value,
  useRouter: () => ({}),
}))

import { SiteNav } from './SiteNav'

describe('SiteNav', () => {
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
      expect(screen.getByRole('link', { name })).toHaveAttribute('aria-current', 'page')
      unmount()
    }
  })
})
