// @vitest-environment jsdom
import { useRef } from 'react'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { SectionJumps } from '@/components/layout/SectionJumps'

function Scope() {
  const ref = useRef<HTMLElement>(null)
  return (
    <main ref={ref}>
      <SectionJumps scopeRef={ref} />
      <div data-section-title="市场概览">a</div>
      <div data-section-title="技术分析">b</div>
      <div data-section-title="风险评估">c</div>
      <div>d</div>
    </main>
  )
}

/** Place the three sections as a page mid-scroll would show them. */
function placeSections(tops: number[]) {
  document.querySelectorAll<HTMLElement>('[data-section-title]').forEach((element, index) => {
    element.getBoundingClientRect = () => ({ top: tops[index] }) as DOMRect
  })
}

function ScopeOne() {
  const ref = useRef<HTMLElement>(null)
  return (
    <main ref={ref}>
      <SectionJumps scopeRef={ref} />
      <div data-section-title="市场概览">a</div>
    </main>
  )
}

/** Run a change, then let the frame the reading is deferred to pass. */
async function settled(change: () => void) {
  await act(async () => {
    change()
    window.dispatchEvent(new Event('scroll'))
    await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
  })
}

describe('SectionJumps', () => {
  it('lists the titled sections of its scope in order and scrolls to the one chosen', () => {
    const smooth = vi.fn()
    HTMLElement.prototype.scrollIntoView = smooth
    render(<Scope />)
    const links = screen.getAllByRole('link')
    expect(links.map(link => link.textContent)).toEqual(['市场概览', '技术分析', '风险评估'])
    fireEvent.click(links[1])
    const target = document.querySelector('[data-section-title="技术分析"]') as HTMLElement
    expect(links[1]).toHaveAttribute('href', `#${target.id}`)
    expect(smooth).toHaveBeenCalledTimes(1)
    expect(smooth.mock.instances[0]).toBe(target)
  })

  it('marks the section under the reading line, and the last one at the end of the page', async () => {
    render(<Scope />)
    const links = screen.getAllByRole('link')
    await settled(() => placeSections([100, 900, 1800]))
    expect(links.map(link => link.getAttribute('aria-current'))).toEqual(['location', null, null])
    await settled(() => placeSections([-500, 90, 900]))
    expect(links.map(link => link.getAttribute('aria-current'))).toEqual([null, 'location', null])
    placeSections([-900, -400, 600])
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(2000)
    Object.defineProperty(document.documentElement, 'scrollHeight', { configurable: true, value: 2700 })
    await settled(() => undefined)
    expect(links.map(link => link.getAttribute('aria-current'))).toEqual([null, null, 'location'])
    vi.restoreAllMocks()
  })

  it('slides a row that overflows so the section being read stays in sight', async () => {
    render(<Scope />)
    const nav = document.querySelector('nav') as HTMLElement
    const scrollTo = vi.fn()
    nav.scrollTo = scrollTo
    Object.defineProperties(nav, {
      scrollWidth: { configurable: true, get: () => 600 },
      clientWidth: { configurable: true, get: () => 300 },
    })
    const lastLink = nav.querySelectorAll('a')[2]
    Object.defineProperty(lastLink, 'offsetLeft', { configurable: true, get: () => 520 })
    Object.defineProperty(lastLink, 'offsetWidth', { configurable: true, get: () => 80 })
    await settled(() => placeSections([100, 900, 1800]))
    scrollTo.mockClear()
    await settled(() => placeSections([-900, -400, 100]))
    const current = nav.querySelector('[aria-current]') as HTMLElement
    expect(current.textContent).toBe('风险评估')
    expect([nav.scrollWidth, nav.clientWidth, nav.scrollTo === scrollTo, nav.querySelectorAll('a').length]).toEqual([600, 300, true, 3])
    expect(scrollTo).toHaveBeenLastCalledWith({ left: 520 - (300 - 80) / 2 })
    // A row that fits states nothing to slide.
    Object.defineProperty(nav, 'scrollWidth', { configurable: true, get: () => 300 })
    scrollTo.mockClear()
    await settled(() => placeSections([100, 900, 1800]))
    expect(scrollTo).not.toHaveBeenCalled()
  })

  it('renders nothing under two sections', () => {
    const { container } = render(<ScopeOne />)
    expect(container.querySelector('nav')).toBeNull()
  })
})
