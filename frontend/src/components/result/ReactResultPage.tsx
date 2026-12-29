'use client'

import { useState, useEffect, useRef } from 'react'
import { useRouter } from 'next/navigation'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { API } from '@/lib/utils'
import type { ReactResultResponse } from '@/lib/utils'
import { toolLabel } from '@/lib/tool-names'
import { RunState } from './ReportBrief'
import { type Reading } from './report-reading'
import { monitorHref, runComplete, runLive } from '@/lib/result-mode'
import { statusZh } from '@/lib/status'
import { ReactReport } from './ReactReport'
import { ReportSkeleton } from './ReportSkeleton'
import { ReportLoadFailure } from './ReportLoadFailure'
import { BackToTop } from '@/components/layout/BackToTop'
import { SectionJumps } from '@/components/layout/SectionJumps'
import {
  ArrowLeft, AlertCircle, Zap, Hash, DollarSign, Wrench, Printer, Copy, Check
} from 'lucide-react'

/* ── ReAct Result View (Markdown Report) ──────────────────────── */

// onSymbols hands the run's symbols to the page, which names the tab with them.
export function ReactResultPage({ threadId, onSymbols }: { threadId: string; onSymbols?: (symbols: string[]) => void }) {
  const router = useRouter()
  const [result, setResult] = useState<(ReactResultResponse & { reading?: Reading }) | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [revision, setRevision] = useState(0)
  const mainRef = useRef<HTMLDivElement>(null)
  const [copied, setCopied] = useState(false)

  // What was asked; a run stored before the result carried it states nothing.
  const resultContext = [result?.symbols?.join('、'), result?.query].filter(Boolean).join(' · ')

  // 复制原始 Markdown 报告(非安全上下文下降级为无反馈)
  const handleCopy = async () => {
    if (!result?.answer) return
    try {
      const view = result.reading
      const metadata = view ? [
        view.symbols.join('、') + ' · ' + (view.observed_at || '时间未知') + ' · ' + view.version,
        ...view.symbols.map(s => {
          const item = view.by_symbol[s]
          return [s, item.currency || '币种未确认', item.as_of || '截止未知', item.audit, ...item.gaps, ...item.evidence.slice(0, 3).map(e => e.ref)].join(' · ')
        }), '原始存档（原文未更新）',
      ].join('\n') + '\n' : ''
      await navigator.clipboard.writeText(metadata + result.answer)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // clipboard API 不可用(http 非安全上下文)——静默降级
    }
  }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const fetchResult = async () => {
      try {
        const data = await API.getReactResult(threadId)
        if (cancelled) return
        setResult(data)
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : '未知错误')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    fetchResult()
    return () => { cancelled = true }
  }, [threadId, revision])

  useEffect(() => {
    if (!loading && !error && threadId && runLive(result?.status)) router.push(monitorHref(threadId))
  }, [router, result?.status, threadId, loading, error])

  useEffect(() => {
    if (result?.symbols?.length) onSymbols?.(result.symbols)
  }, [result?.symbols, onSymbols])

  if (loading) {
    return (
      <div className="min-h-screen bg-gradient-to-b from-slate-50 to-white">
        <div className="max-w-6xl mx-auto px-4 py-6">
          <Card>
            <CardContent className="p-6 md:p-8">
              <ReportSkeleton />
            </CardContent>
          </Card>
        </div>
      </div>
    )
  }

  if (error || !result) {
    return <ReportLoadFailure message={error || '未找到结果'} onRetry={() => setRevision(value => value + 1)} />
  }

  if (result.status && !runComplete(result.status)) {
    return <RunState threadId={threadId} status={result.status} reason={result.answer} symbols={result.symbols} query={result.query} />
  }
  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-50 to-white">
      <header className="bg-white border-b sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-4 min-w-0">
            <Button variant="ghost" size="icon" className="no-print" onClick={() => router.push('/')}>
              <ArrowLeft className="h-5 w-5" />
              <span className="sr-only">返回工作台</span>
            </Button>
            <div>
              <h1 className="text-2xl font-bold text-slate-900">智能体研究报告</h1>
              {resultContext && (
                <p className="text-sm text-slate-500 truncate max-w-[65vw] sm:max-w-md" title={resultContext}>
                  {resultContext}
                </p>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Button
              variant="outline"
              size="sm"
              className="no-print h-8"
              onClick={handleCopy}
              title="复制原始 Markdown 报告"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 mr-1.5 text-green-700" />
                  已复制
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5 mr-1.5" />
                  复制 Markdown
                </>
              )}
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="no-print h-8"
              onClick={() => window.print()}
              title="打印或另存为 PDF(自动隐藏导航与操作区)"
            >
              <Printer className="h-3.5 w-3.5 mr-1.5" />
              导出 PDF
            </Button>
            <Badge variant={result.status === 'completed' ? 'success' : 'outline'}>{statusZh(result.status || 'unknown')}</Badge>
          </div>
        </div>
      </header>

      <div ref={mainRef} className="max-w-6xl mx-auto px-4 py-6">
        <SectionJumps scopeRef={mainRef} />
        <div className="mt-4 grid grid-cols-1 lg:grid-cols-4 print:block print:mt-0 gap-6">
          {/* Main content: Markdown report */}
          <div className="lg:col-span-3">
            {/* No border or padding in print: the page margin frames the report and no
                trailing edge of the card can spill onto an extra blank page. */}
            <Card className="print-break print:border-0 print:bg-transparent print:shadow-none print:rounded-none">
              <CardContent className="p-3 md:p-6 print:p-0">
                <ReactReport reading={result.reading} answer={result.answer} report={result.report} threadId={threadId} symbols={result.symbols ?? []} />
              </CardContent>
            </Card>
          </div>

          {/* Sidebar: Metadata (打印/导出 PDF 时隐藏——运营信息不进报告) */}
          <details className="space-y-4 no-print"><summary className="cursor-pointer font-medium">研究过程</summary>
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <Zap className="h-4 w-4" />
                  分析概要
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center gap-3">
                  <Hash className="h-4 w-4 text-muted-foreground" />
                  <div>
                    <p className="text-xs text-muted-foreground">迭代次数</p>
                    <p className="font-semibold">{result.iterations}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <DollarSign className="h-4 w-4 text-muted-foreground" />
                  <div>
                    <p className="text-xs text-muted-foreground">估算成本</p>
                    <p className="font-semibold">${result.cost.toFixed(4)}</p>
                  </div>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <Wrench className="h-4 w-4" />
                  已调用工具
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex flex-wrap gap-2">
                  {result.tools_used.map((tool, i) => (
                    <Badge key={i} variant="outline" className="font-mono text-xs">
                      {toolLabel(tool, result.tool_names_zh)}
                    </Badge>
                  ))}
                  {result.tools_used.length === 0 && (
                    <p className="text-sm text-muted-foreground">无工具调用</p>
                  )}
                </div>
              </CardContent>
            </Card>

            <div className="space-y-2">
              <Button className="w-full" onClick={() => router.push('/')}>
                开始新分析
              </Button>
            </div>
          </details>
        </div>
      </div>
      <BackToTop />
    </div>
  )
}
