import type { Metadata, Viewport } from 'next'
import Link from 'next/link'
import { LineChart } from 'lucide-react'
import { SiteNav } from '@/components/layout/SiteNav'
import { navDescription } from '@/components/layout/nav-labels'
import './globals.css'

export const metadata: Metadata = {
  title: 'Stock Agent · 智能股票研究平台',
  description: '量化投研工作台：个股的多智能体研究报告与单股回测，选股策略的因子检验、组合回测与滚动前推检验，以及模拟盘。',
}

export const viewport: Viewport = {
  themeColor: '#2563eb',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="zh-CN">
      <body>
        <div className="min-h-screen bg-background flex flex-col">
          {/* The first thing Tab reaches: past the word mark and the page list, to what the page says. */}
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-3 focus:z-[60] focus:rounded-md focus:bg-blue-700 focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-white"
          >
            跳到主要内容
          </a>
          <header className="site-header sticky top-0 z-50 border-b border-slate-200/70 bg-white/80 backdrop-blur-md">
            <div className="container mx-auto px-4 py-3">
              <div className="flex items-center justify-between">
                <Link href="/" className="flex items-center gap-2.5 group">
                  <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 flex items-center justify-center shadow-lg shadow-blue-600/20 group-hover:shadow-blue-600/30 group-hover:scale-105 transition-all">
                    <LineChart className="h-5 w-5 text-white" />
                  </div>
                  <div>
                    <p className="text-lg font-bold tracking-tight leading-none">Stock Agent</p>
                    <p className="hidden sm:block whitespace-nowrap text-[11px] text-muted-foreground -mt-0.5">{navDescription}</p>
                  </div>
                </Link>
                <SiteNav />
              </div>
            </div>
          </header>
          {/* The phone tab bar is fixed at the bottom, so the page ends above it on a phone. */}
          <main id="main" tabIndex={-1} className="flex-1 pb-16 sm:pb-0 outline-none">
            {children}
          </main>
          <footer className="site-footer border-t border-slate-200/70 mt-12">
            <div className="container mx-auto px-4 py-5 text-center text-xs text-muted-foreground">
              Stock Agent · 多智能体股票研究系统 · 报告仅供研究参考，不构成投资建议
            </div>
          </footer>
        </div>
      </body>
    </html>
  )
}
