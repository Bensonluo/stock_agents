'use client'

import { useEffect } from 'react'

/**
 * Names the page in the browser tab, the history list and a screen reader's window
 * title: the page's own name first, then the site. Each page states its name; a
 * page of this product is a client component, which cannot export `metadata`.
 *
 * React also manages the head (it places the title the layout states there), and
 * may put that title back after this page named itself, so the name is held while
 * the page is open rather than written once.
 */
// The subject a page names first in the tab: up to three of its symbols, then 等 when more
// were named. A tab lists many pages of one kind side by side, so what differs leads.
export function tabSubject(symbols?: readonly (string | null)[] | null) {
  const named = (symbols ?? []).filter((symbol): symbol is string => Boolean(symbol))
  if (!named.length) return ''
  const shown = named.slice(0, 3).join('、')
  return named.length > 3 ? `${shown}等` : shown
}

export function DocumentTitle({ title, subject }: { title: string; subject?: string }) {
  useEffect(() => {
    const wanted = `${subject ? `${subject} ` : ''}${title} · Stock Agent`
    const titleElement = document.querySelector('title')
    const before = titleElement?.textContent ?? ''
    const hold = () => {
      if (document.title !== wanted) document.title = wanted
    }
    hold()
    const observer = new MutationObserver(hold)
    // The title can be reached through the whole document: Next streams a page's
    // metadata into the body before React lifts it into the head.
    observer.observe(document.documentElement, { childList: true, subtree: true, characterData: true })
    return () => {
      observer.disconnect()
      if (titleElement?.isConnected) titleElement.textContent = before
    }
  }, [title, subject])
  return null
}
