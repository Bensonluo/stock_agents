'use client'

import Link from 'next/link'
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

export function SiteNav() {
  const pathname = usePathname()

  return (
    <nav className="flex items-end gap-3 overflow-x-auto whitespace-nowrap max-w-full min-w-0" aria-label="主导航">
      {NAV_ITEMS.map(({ href, label, icon: Icon, exact, divider }) => {
        const active = exact ? pathname === href : pathname.startsWith(href)
        return (
          <div key={href} className="flex items-center gap-1 shrink-0">
            {divider && <span aria-hidden className="mx-1 h-5 w-px bg-slate-200" />}
            <Link
              href={href}
              aria-current={active ? 'page' : undefined}
              className={`flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg transition-colors ${
                active
                  ? 'bg-blue-50 text-blue-700 font-medium'
                  : 'text-muted-foreground hover:text-foreground hover:bg-slate-100'
              }`}
            >
              <Icon className="h-4 w-4" />
              <span className="hidden sm:inline">{label}</span>
            </Link>
          </div>
        )
      })}
    </nav>
  )
}
