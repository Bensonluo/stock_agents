'use client'

import { useEffect, useRef, useState, type RefObject } from 'react'
import { cn } from '@/lib/utils'

/** At most this many sections are listed, in the order the page states them. */
const MAX_SECTIONS = 12

type Section = { id: string; label: string }

/** The distance from the top of the window a section reaches to count as the one being read. */
const READING_LINE_PX = 140

/**
 * A row of links to the titled sections of a long page, so a reader can jump
 * to one without scrolling past the rest. A section states its name with
 * `data-section-title`; a page with fewer than two states no row. The row
 * stays under the page header while the page scrolls, the way a long article's
 * in-page links do.
 */
export function SectionJumps({ scopeRef }: { scopeRef: RefObject<HTMLElement | null> }) {
  const [sections, setSections] = useState<Section[]>([])
  const [currentId, setCurrentId] = useState<string | null>(null)
  const navRef = useRef<HTMLElement>(null)

  useEffect(() => {
    const scope = scopeRef.current
    if (!scope) return
    const next = Array.from(scope.querySelectorAll<HTMLElement>('[data-section-title]'))
      .slice(0, MAX_SECTIONS)
      .map((element, index) => {
        if (!element.id) element.id = `section-${index + 1}`
        element.classList.add('scroll-mt-32')
        return { id: element.id, label: element.dataset.sectionTitle || '' }
      })
      .filter(section => section.label.length > 0)
    setSections(next)

    // The section being read is the last one whose top has passed the reading
    // line; at the end of the page it is the last one, which may never reach
    // the line when the page cannot scroll further.
    const read = () => {
      const scrolled = window.scrollY > 0
      const atEnd =
        scrolled && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2
      let reading = next[0]?.id ?? null
      if (atEnd) reading = next[next.length - 1]?.id ?? null
      else {
        for (const section of next) {
          const top = document.getElementById(section.id)?.getBoundingClientRect().top
          if (top !== undefined && top <= READING_LINE_PX) reading = section.id
        }
      }
      setCurrentId(reading)
    }
    let frame = 0
    const onScroll = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(read)
    }
    read()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll, { passive: true })
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
    }
  }, [scopeRef])

  // On a narrow screen the row slides sideways; keep the section being read in sight.
  useEffect(() => {
    const nav = navRef.current
    if (!nav || nav.scrollWidth <= nav.clientWidth) return
    const link = nav.querySelector<HTMLElement>('[aria-current="location"]')
    if (link) nav.scrollTo({ left: link.offsetLeft - (nav.clientWidth - link.offsetWidth) / 2 })
  }, [currentId, sections])

  if (sections.length < 2) return null

  const reduced =
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches

  return (
    <nav
      ref={navRef}
      aria-label="本页目录"
      className="no-print sticky top-[4.5rem] z-[5] -mx-1 flex gap-2 overflow-x-auto rounded-lg bg-white/90 px-1 py-2 backdrop-blur sm:flex-wrap"
    >
      {sections.map(section => (
        <a
          key={section.id}
          href={`#${section.id}`}
          aria-current={section.id === currentId ? 'location' : undefined}
          onClick={event => {
            const target = document.getElementById(section.id)
            if (!target) return
            event.preventDefault()
            setCurrentId(section.id)
            target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
          }}
          className={cn(
            'inline-flex min-h-11 shrink-0 items-center whitespace-nowrap rounded-full border px-3 py-1.5 text-sm hover:border-slate-300 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
            section.id === currentId
              ? 'border-slate-400 bg-slate-100 text-slate-900'
              : 'border-slate-200 bg-white text-slate-700'
          )}
        >
          {section.label}
        </a>
      ))}
    </nav>
  )
}
