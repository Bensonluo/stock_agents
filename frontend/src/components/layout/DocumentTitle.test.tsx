// @vitest-environment jsdom
import { act, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { DocumentTitle, tabSubject } from './DocumentTitle'

describe('DocumentTitle', () => {
  beforeEach(() => {
    document.head.innerHTML = '<title>Stock Agent · 智能股票研究平台</title>'
  })

  afterEach(() => {
    document.head.innerHTML = '<title></title>'
  })

  it('names the page first and the site after it in the tab title', () => {
    const { rerender, unmount } = render(<DocumentTitle title="个股研究" />)
    expect(document.title).toBe('个股研究 · Stock Agent')

    rerender(<DocumentTitle title="模拟盘" />)
    expect(document.title).toBe('模拟盘 · Stock Agent')

    // A page that goes away leaves the title it found.
    unmount()
    expect(document.title).toBe('Stock Agent · 智能股票研究平台')
  })

  it('names the page again when the head puts another title back', async () => {
    render(<DocumentTitle title="研究方案" />)
    const held = document.head.querySelector('title') as HTMLTitleElement

    // The layout's title, written over the page's own.
    await act(async () => {
      held.textContent = 'Stock Agent · 智能股票研究平台'
    })
    expect(document.title).toBe('研究方案 · Stock Agent')

    // A title element put in its place.
    await act(async () => {
      held.remove()
      document.head.insertAdjacentHTML('afterbegin', '<title>Stock Agent · 智能股票研究平台</title>')
    })
    expect(document.title).toBe('研究方案 · Stock Agent')
  })

  it('leads the tab title with the record a page names', () => {
    const { rerender } = render(<DocumentTitle title="研究报告" />)
    expect(document.title).toBe('研究报告 · Stock Agent')

    // The report arrives: the tab names what it reads, and a new name replaces the old.
    rerender(<DocumentTitle title="研究报告" subject={tabSubject(['600519', 'AAPL'])} />)
    expect(document.title).toBe('600519、AAPL 研究报告 · Stock Agent')
    rerender(<DocumentTitle title="研究报告" subject={tabSubject(['AAPL'])} />)
    expect(document.title).toBe('AAPL 研究报告 · Stock Agent')
  })

  it('keeps a tab subject to three symbols', () => {
    expect(tabSubject(undefined)).toBe('')
    expect(tabSubject(null)).toBe('')
    expect(tabSubject([])).toBe('')
    expect(tabSubject([null as unknown as string])).toBe('')
    expect(tabSubject(['600519'])).toBe('600519')
    expect(tabSubject(['600519', 'AAPL', '00700', 'TSLA'])).toBe('600519、AAPL、00700等')
  })

  it('adds nothing to the page', () => {
    const { container } = render(<DocumentTitle title="复盘" />)
    expect(container).toBeEmptyDOMElement()
  })
})
