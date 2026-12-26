'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { usePathname } from 'next/navigation'
import {
  LineChart,
  FlaskConical,
  FolderKanban,
  LayoutDashboard,
  BookmarkPlus,
  PieChart,
  NotebookPen,
  History,
  MoreHorizontal,
  Shield,
  SlidersHorizontal,
  type LucideIcon,
} from 'lucide-react'

type NavItem = { href: string; label: string; icon: LucideIcon; exact?: boolean; divider?: boolean }

// One research workbench, listed in the order of the three questions a reader brings:
// how one stock reads, whether a selection method holds up, and what a simulated account holds.
// The result and the run-monitor pages are reached from a record and are not listed.
// A `divider` item opens a new question.
export const NAV_ITEMS: NavItem[] = [
  { href: '/', label: '工作台', icon: LayoutDashboard, exact: true },
  { href: '/research', label: '个股研究', icon: LineChart },
  { href: '/backtest', label: '个股回测', icon: FlaskConical },
  { href: '/quant', label: '选股策略', icon: SlidersHorizontal, divider: true },
  { href: '/plans', label: '研究方案', icon: FolderKanban },
  { href: '/paper', label: '模拟盘', icon: Shield, divider: true },
  { href: '/portfolio', label: '我的组合', icon: PieChart },
  { href: '/watchlist', label: '我的跟踪', icon: BookmarkPlus },
  { href: '/reviews', label: '复盘', icon: NotebookPen },
  { href: '/history', label: '历史记录', icon: History, divider: true },
]

// A phone screen holds the three questions a reader brings and the workbench, each a thumb's
// reach away at the bottom of the screen; the pages a reader opens less often sit behind 更多.
const MOBILE_TAB_HREFS: readonly string[] = ['/', '/research', '/quant', '/paper']

// The ring a link shows when Tab, not a pointer, brings it into focus.
const FOCUS = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2'

export function SiteNav() {
  const pathname = usePathname()
  const [moreOpen, setMoreOpen] = useState(false)
  const isActive = (item: NavItem) =>
    item.exact ? pathname === item.href : pathname.startsWith(item.href)
  const tabs = NAV_ITEMS.filter((item) => MOBILE_TAB_HREFS.includes(item.href))
  const moreItems = NAV_ITEMS.filter((item) => !MOBILE_TAB_HREFS.includes(item.href))
  const moreHoldsActive = moreItems.some(isActive)

  useEffect(() => {
    setMoreOpen(false)
  }, [pathname])

  // The phone bar is rendered at the body: the header's backdrop filter would otherwise hold a
  // fixed child to the header instead of the viewport.
  const [mounted, setMounted] = useState(false)
  useEffect(() => {
    setMounted(true)
  }, [])

  return (
    <>
      <nav
        className="hidden sm:flex items-end gap-3 overflow-x-auto whitespace-nowrap max-w-full min-w-0"
        aria-label="主导航"
      >
        {NAV_ITEMS.map(({ href, label, icon: Icon, exact, divider }) => {
          const active = exact ? pathname === href : pathname.startsWith(href)
          return (
            <div key={href} className="flex items-center gap-1 shrink-0">
              {divider && <span aria-hidden className="mx-1 h-5 w-px bg-slate-200" />}
              <Link
                href={href}
                aria-current={active ? 'page' : undefined}
                className={`flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg transition-colors ${FOCUS} ${
                  active
                    ? 'bg-blue-50 text-blue-700 font-medium'
                    : 'text-muted-foreground hover:text-foreground hover:bg-slate-100'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{label}</span>
              </Link>
            </div>
          )
        })}
      </nav>
      {mounted &&
        createPortal(
          <nav
            className="sm:hidden fixed bottom-0 inset-x-0 z-50 border-t border-slate-200/70 bg-white/95 backdrop-blur-md pb-[env(safe-area-inset-bottom)]"
            aria-label="手机导航"
          >
            {moreOpen && (
              <ul className="grid grid-cols-3 gap-1 p-2 border-b border-slate-200/70">
                {moreItems.map(({ href, label, icon: Icon }) => {
                  const active = pathname.startsWith(href)
                  return (
                    <li key={href}>
                      <Link
                        href={href}
                        aria-current={active ? 'page' : undefined}
                        className={`flex flex-col items-center gap-1 rounded-lg px-2 py-2 text-xs ${FOCUS} ${
                          active ? 'bg-blue-50 text-blue-700 font-medium' : 'text-muted-foreground'
                        }`}
                      >
                        <Icon className="h-5 w-5" />
                        {label}
                      </Link>
                    </li>
                  )
                })}
              </ul>
            )}
            <ul className="flex items-stretch">
              {tabs.map(({ href, label, icon: Icon, exact }) => {
                const active = exact ? pathname === href : pathname.startsWith(href)
                return (
                  <li key={href} className="flex-1">
                    <Link
                      href={href}
                      aria-current={active ? 'page' : undefined}
                      className={`flex flex-col items-center gap-0.5 py-2 text-[10px] ${FOCUS} ${
                        active ? 'text-blue-700 font-medium' : 'text-muted-foreground'
                      }`}
                    >
                      <Icon className="h-5 w-5" />
                      {label}
                    </Link>
                  </li>
                )
              })}
              <li className="flex-1">
                <button
                  type="button"
                  aria-expanded={moreOpen}
                  aria-label="更多页面"
                  onClick={() => setMoreOpen((open) => !open)}
                  className={`flex w-full flex-col items-center gap-0.5 py-2 text-[10px] ${FOCUS} ${
                    moreOpen || moreHoldsActive
                      ? 'text-blue-700 font-medium'
                      : 'text-muted-foreground'
                  }`}
                >
                  <MoreHorizontal className="h-5 w-5" />
                  更多
                </button>
              </li>
            </ul>
          </nav>,
          document.body
        )}
    </>
  )
}
