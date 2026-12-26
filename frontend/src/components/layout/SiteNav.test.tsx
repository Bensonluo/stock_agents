// @vitest-environment jsdom
import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const pathname = vi.hoisted(() => ({ value: '/' }))

vi.mock('next/navigation', () => ({
  usePathname: () => pathname.value,
  useRouter: () => ({}),
}))

import { SiteNav } from './SiteNav'

// A laid-out width, which jsdom does not give: every page and 更多 reads 100 wide, with no gap.
function layoutWidth(navWidth: number) {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
    return this.getAttribute('aria-label') === '主导航' ? navWidth : 0
  })
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(
    () => ({ width: 100, height: 0, top: 0, left: 0, right: 100, bottom: 0, x: 0, y: 0, toJSON: () => ({}) }),
  )
}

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

  it('holds the pages a narrower line cannot fit behind 更多, instead of scrolling them out of sight', () => {
    // Ten pages of 100 and 更多 of 100: three pages and 更多 fit 450.
    layoutWidth(450)
    pathname.value = '/history'
    render(<SiteNav />)

    const nav = screen.getByRole('navigation', { name: '主导航' })
    expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual(['工作台', '个股研究', '个股回测'])
    // 更多 is marked as the page the reader is on, as on a phone.
    const more = within(nav).getByRole('button', { name: '更多页面' })
    expect(more).toHaveClass('text-blue-700')

    fireEvent.click(more)
    const history = within(nav).getByRole('link', { name: '历史记录' })
    expect(history).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getAllByRole('link')).toHaveLength(10)

    fireEvent.keyDown(document, { key: 'Escape' })
    expect(within(nav).queryByRole('link', { name: '历史记录' })).not.toBeInTheDocument()

    fireEvent.click(more)
    fireEvent.mouseDown(document.body)
    expect(within(nav).queryByRole('link', { name: '历史记录' })).not.toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('lists every page again when the line is wide enough for all of them', () => {
    layoutWidth(1000)
    render(<SiteNav />)

    const nav = screen.getByRole('navigation', { name: '主导航' })
    expect(within(nav).getAllByRole('link')).toHaveLength(10)
    expect(within(nav).queryByRole('button', { name: '更多页面' })).not.toBeInTheDocument()
    vi.restoreAllMocks()
  })
})
