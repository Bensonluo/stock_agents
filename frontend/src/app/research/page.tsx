'use client'

import { fetchOrUnreachable } from '@/lib/api-error'
import Link from 'next/link'
import { Suspense, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { runHref, runComplete } from '@/lib/result-mode'
import { statusZh } from '@/lib/status'
import { ReportComparison } from '@/components/tracking/ReportComparison'
import { symbolsFromSearch } from '@/lib/research-links'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import {
  Loader2, History, Search, Trash2, Clock,
  CheckCircle2, XCircle, AlertCircle, ChevronRight, Sparkles,
} from 'lucide-react'
import { API } from '@/lib/utils'
import { request } from '@/lib/research-api'
import {
  DeleteRecordDialog,
  deleteTriggerId,
  recordName,
  type Dependents,
} from '@/components/history/DeleteRecordDialog'
import { SignalQualityCard } from '@/components/history/SignalQualityCard'
import { PageHeader } from '@/components/layout/PageHeader'
import { DocumentTitle } from '@/components/layout/DocumentTitle'
import { LIST_SEPARATORS } from '@/lib/parse'

// The codes of the field, as a list: a Chinese keyboard gives a full-width comma,
// and the home page's example writes a 、 between its codes.
const splitSymbols = (value: string): string[] =>
  value.split(LIST_SEPARATORS).map(s => s.trim()).filter(Boolean)

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000') + '/api'

interface HistoryItem {
  can_delete?: boolean
  id: number
  thread_id: string
  symbols: string[]
  query: string
  status: string
  created_at: string
  updated_at: string
  execution_time: number
}

interface HistoryResponse {
  items: HistoryItem[]
  total: number
  page: number
  page_size: number
  has_more: boolean
}

const QUICK_SYMBOLS = [
  { symbol: 'AAPL', label: 'Apple' },
  { symbol: 'MSFT', label: '微软' },
  { symbol: 'NVDA', label: '英伟达' },
  { symbol: '600519', label: '贵州茅台' },
  { symbol: '00700', label: '腾讯控股' },
]

const EXAMPLE_QUERIES = [
  '分析这只股票的投资价值',
  '多方和空方各自的核心论据是什么？',
  '当前估值处于什么区间，有哪些风险？',
  '适合长期持有还是短线交易？',
]

// `useSearchParams` reads the code a holding's link names; the page is rendered on the client for it.
export default function HomePage() {
  return (
    <Suspense>
      <ResearchForm />
    </Suspense>
  )
}

function ResearchForm() {
  const params = useSearchParams()
  return <HomeWorkbench key={params.toString()} />
}

function HomeWorkbench() {
  const router = useRouter()
  const [tab, setTab] = useState('analyze')
  const params = useSearchParams()

  // A link names one stock and pre-fills it; otherwise the stock is the reader's to name, since a
  // page that opens on one code reads as a recommendation of it. The chips below name choices.
  const [symbols, setSymbols] = useState(() => symbolsFromSearch(params) ?? '')
  // A link may name the question to ask instead of a stock: the home page's examples do.
  const [query, setQuery] = useState(() => params.get('q')?.trim() || '分析这只股票的投资价值')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<{
    threadId: string
    record: string
    dependents: Dependents
  } | null>(null)
  // The record whose dependents are being read for its confirmation; its button then shows it is busy.
  const [openingDelete, setOpeningDelete] = useState<string | null>(null)
  // The field a validation refusal names; it is marked invalid and takes focus.
  const [invalidField, setInvalidField] = useState<'symbols' | 'query' | null>(null)

  const [history, setHistory] = useState<HistoryItem[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(false)
  const [searchKeyword, setSearchKeyword] = useState('')

  const fetchHistory = async (pageNum: number = 1, keyword: string = '') => {
    setHistoryLoading(true)
    try {
      let url = `${API_BASE}/history?page=${pageNum}&page_size=10`
      if (keyword) {
        url = `${API_BASE}/history/search?keyword=${encodeURIComponent(keyword)}&limit=10`
      }

      const res = await fetchOrUnreachable(url)
      if (!res.ok) throw new Error('获取历史记录失败')

      const data: HistoryResponse = await res.json()

      if (pageNum === 1) {
        setHistory(data.items)
      } else {
        setHistory(prev => [...prev, ...data.items])
      }
      setHasMore(data.has_more)
      setPage(pageNum)
    } catch (e) {
      console.error('获取历史记录失败：', e)
    } finally {
      setHistoryLoading(false)
    }
  }

  useEffect(() => {
    if (tab === 'history') {
      fetchHistory(1, searchKeyword)
    }
  }, [tab, searchKeyword])

  const handleAnalyze = async () => {
    setLoading(true)
    setError(null)
    setInvalidField(null)

    const symbolList = splitSymbols(symbols).map(s => s.toUpperCase())

    if (symbolList.length === 0) {
      setError('请输入至少一个股票代码')
      setInvalidField('symbols')
      setLoading(false)
      return
    }

    // Mirrors the backend MAX_SYMBOLS_PER_REQUEST default (client guard is
    // UX; the server validator is authoritative — a drifted local guard
    // still gets 422'd).
    if (symbolList.length > 10) {
      setError('最多支持 10 个股票代码')
      setInvalidField('symbols')
      setLoading(false)
      return
    }

    if (!query.trim()) {
      setError('请输入研究问题')
      setInvalidField('query')
      setLoading(false)
      return
    }

    try {
      const data = await API.reactAnalyze({ query, symbols: symbolList })
      router.push(`/monitoring?thread_id=${data.thread_id}&mode=react`)
    } catch (e) {
      setError(e instanceof Error ? e.message : '发生错误')
    } finally {
      setLoading(false)
    }
  }

  // ⌘/Ctrl + Enter 在任意输入框内直接提交
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && !loading) {
      e.preventDefault()
      handleAnalyze()
    }
  }

  // A deletion is confirmed through the same dialog the history page opens.
  const handleDelete = async (threadId: string, e: React.MouseEvent) => {
    e.stopPropagation()
    if (deleting || openingDelete) return
    setOpeningDelete(threadId)
    try {
      const dependents = await request<Dependents>(
        `/history/${encodeURIComponent(threadId)}/dependents`,
      )
      const item = history.find((entry) => entry.thread_id === threadId)
      setDeleting({
        threadId,
        dependents,
        record: (item && recordName(item)) || threadId,
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : '读取关联记录失败')
    } finally {
      setOpeningDelete(null)
    }
  }
  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed': return <CheckCircle2 className="h-4 w-4 text-green-500" />
      case 'failed': return <XCircle className="h-4 w-4 text-red-500" />
      case 'running': return <Loader2 className="h-4 w-4 text-blue-500 animate-spin" />
      default: return <AlertCircle className="h-4 w-4 text-gray-500" />
    }
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'completed': return 'bg-green-100 text-green-700'
      case 'failed': return 'bg-red-100 text-red-700'
      case 'running': return 'bg-blue-100 text-blue-700'
      default: return 'bg-gray-100 text-gray-600'
    }
  }

  const formatTime = (dateStr: string) => {
    const date = new Date(dateStr)
    return date.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit'
    })
  }

  // A refusal is announced by the alert; focus follows it to the field it names.
  useEffect(() => {
    if (invalidField) document.getElementById(invalidField)?.focus()
  }, [invalidField])

  return (
    <div className="max-w-4xl mx-auto px-4 py-6">
      {deleting && (
        <DeleteRecordDialog
          threadId={deleting.threadId}
          record={deleting.record}
          dependents={deleting.dependents}
          triggerId={deleteTriggerId(deleting.threadId)}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            const gone = deleting.threadId
            setDeleting(null)
            setHistory((prev) => prev.filter((h) => h.thread_id !== gone))
          }}
        />
      )}
      <DocumentTitle title="个股研究" /><PageHeader
        eyebrow="投研"
        title="个股研究"
        description="输入股票代码与研究问题，智能体自主调用数据、分析、估值与风险工具，汇总成一份证据可查的研究报告。"
        icon={Sparkles}
      />

      <div className="mt-6">
        <Tabs value={tab} onValueChange={setTab} className="w-full">
          <TabsList className="grid w-full grid-cols-2 mb-4 shadow-sm">
            <TabsTrigger value="analyze" className="flex items-center gap-2">
              <Sparkles className="h-4 w-4" />
              新建分析
            </TabsTrigger>
            <TabsTrigger value="history" className="flex items-center gap-2">
              <History className="h-4 w-4" />
              历史记录
            </TabsTrigger>
          </TabsList>

          <TabsContent value="analyze">
            <Card className="shadow-xl shadow-slate-900/10 border-slate-200/80">
              <CardContent className="p-5 md:p-6 space-y-4" onKeyDown={handleKeyDown}>
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <Label htmlFor="symbols">股票代码</Label>
                    <span className="text-xs text-muted-foreground">美股 · A 股 · 港股 · 一次最多 10 个</span>
                  </div>
                  <Input
                    id="symbols"
                    aria-invalid={invalidField === 'symbols'}
                    aria-describedby={invalidField === 'symbols' ? 'research-error' : undefined}
                    placeholder="如 AAPL, TSLA, 600519, 00700"
                    value={symbols}
                    onChange={(e) => setSymbols(e.target.value)}
                    disabled={loading}
                    className="h-11 text-base"
                  />
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {QUICK_SYMBOLS.map(({ symbol, label }) => (
                      <button
                        key={symbol}
                        type="button"
                        disabled={loading}
                        aria-pressed={splitSymbols(symbols).includes(symbol)}
                        onClick={() => setSymbols(prev => {
                          const parts = splitSymbols(prev)
                          return parts.includes(symbol) ? parts.filter(s => s !== symbol).join(', ') : [...parts, symbol].join(', ')
                        })}
                        className={`rounded-full border px-2.5 py-1 text-xs transition-colors disabled:opacity-50 ${
                          splitSymbols(symbols).includes(symbol)
                            ? 'border-blue-600 bg-blue-50 text-blue-700 font-medium'
                            : 'border-slate-200 bg-white text-slate-600 hover:border-slate-400'
                        }`}
                      >
                        {symbol} <span className="text-slate-600">{label}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="query">研究问题</Label>
                  <Textarea
                    id="query"
                    aria-invalid={invalidField === 'query'}
                    aria-describedby={invalidField === 'query' ? 'research-error' : undefined}
                    placeholder="描述你想了解的内容..."
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    disabled={loading}
                    rows={3}
                    className="text-base"
                  />
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {EXAMPLE_QUERIES.map(eq => (
                      <button
                        key={eq}
                        type="button"
                        disabled={loading}
                        onClick={() => setQuery(eq)}
                        className={`rounded-full border px-2.5 py-1 text-xs transition-colors disabled:opacity-50 ${
                          query === eq
                            ? 'border-indigo-600 bg-indigo-50 text-indigo-700 font-medium'
                            : 'border-slate-200 bg-white text-slate-600 hover:border-slate-400'
                        }`}
                      >
                        {eq}
                      </button>
                    ))}
                  </div>
                </div>

                {error && (
                  <div role="alert" id="research-error" className="flex items-start gap-2 p-3 text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg">
                    <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
                    <span>{error}</span>
                  </div>
                )}

                <Button
                  className="w-full h-12 text-base font-semibold shadow-lg shadow-blue-600/25"
                  size="lg"
                  onClick={handleAnalyze}
                  disabled={loading}
                >
                  {loading ? (
                    <>
                      <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                      正在启动研究...
                    </>
                  ) : (
                    <>
                      <Sparkles className="mr-2 h-5 w-5" />
                      开始研究
                    </>
                  )}
                </Button>
                <p className="text-center text-xs text-muted-foreground">
                  智能体将自主调用数据、分析、估值与风险工具，约 1 到 2 分钟出报告
                  <span className="ml-2 hidden sm:inline text-slate-500">
                    · <kbd className="px-1.5 py-0.5 rounded border border-slate-200 bg-slate-50 font-mono text-[10px]">⌘/Ctrl</kbd>
                    {' + '}
                    <kbd className="px-1.5 py-0.5 rounded border border-slate-200 bg-slate-50 font-mono text-[10px]">Enter</kbd> 快速提交
                  </span>
                </p>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="history" className="space-y-6">
            <SignalQualityCard />
            <Card className="shadow-lg shadow-slate-900/5">
              <CardHeader>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <CardTitle>研究历史</CardTitle>
                    <CardDescription>点击记录查看完整报告</CardDescription>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="relative">
                      <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                      <Input
                        className="pl-8 w-full sm:w-48"
                        placeholder="搜索..."
                        value={searchKeyword}
                        onChange={(e) => setSearchKeyword(e.target.value)}
                      />
                    </div>
                    {/* 独立历史页(分页/统计/状态筛选)在此前全应用无入口 */}
                    <Button variant="outline" size="sm" asChild className="shrink-0">
                      <Link href="/history">
                        完整历史
                        <ChevronRight className="ml-1 h-4 w-4" />
                      </Link>
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {historyLoading && history.length === 0 ? (
                  <div className="flex items-center justify-center py-12">
                    <Loader2 className="h-6 w-6 animate-spin text-blue-500" />
                  </div>
                ) : history.length === 0 ? (
                  <div className="text-center py-12 text-muted-foreground">
                    <History className="h-12 w-12 mx-auto mb-3 opacity-50" />
                    <p>暂无历史记录</p>
                    <p className="text-sm mt-1">开始第一次研究吧</p>
                    <Button
                      variant="outline"
                      className="mt-4"
                      onClick={() => setTab('analyze')}
                    >
                      新建分析
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {history.map((item) => {
                      const isReact = item.thread_id.startsWith('react-')
                      return (
                        <div
                          key={item.thread_id}
                          className="flex items-center justify-between p-4 rounded-lg border hover:bg-slate-50 cursor-pointer transition-colors"
                          onClick={() => router.push(runHref(item))}
                        >
                          <div className="flex items-center gap-4 flex-1 min-w-0">
                            {getStatusIcon(item.status)}
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="font-medium truncate">
                                  {item.symbols.join(', ')}
                                </span>
                                <Badge variant="outline" className={getStatusColor(item.status)}>
                                  {statusZh(item.status)}
                                </Badge>
                                {isReact && (
                                  <Badge variant="outline" className="bg-blue-50 text-blue-700 border-blue-200">
                                    智能体
                                  </Badge>
                                )}
                              </div>
                              <p className="text-sm text-muted-foreground truncate mt-1">
                                {item.query || '无描述'}
                              </p>
                              <div className="flex items-center gap-4 mt-2 text-xs text-muted-foreground">
                                <span className="flex items-center gap-1">
                                  <Clock className="h-3 w-3" />
                                  {formatTime(item.created_at)}
                                </span>
                                {item.execution_time > 0 && (
                                  <span>{item.execution_time.toFixed(1)}秒</span>
                                )}
                              </div>
                            </div>
                          </div>
                          <div className="flex items-center gap-2">
                            {runComplete(item.status) && <div onClick={event => event.stopPropagation()}>
                              {item.symbols.map(symbol => <ReportComparison key={symbol} threadId={item.thread_id} symbol={symbol} />)}
                            </div>}
                            {item.can_delete !== false && <Button
                              id={deleteTriggerId(item.thread_id)}
                              variant="ghost"
                              size="icon"
                              aria-label={`删除记录：${recordName(item)}`}
                              onClick={(e) => handleDelete(item.thread_id, e)}
                              disabled={openingDelete !== null}
                              className="text-muted-foreground hover:text-red-500"
                            >
                              {openingDelete === item.thread_id ? (
                                <Loader2 aria-hidden className="h-4 w-4 animate-spin" />
                              ) : (
                                <Trash2 aria-hidden className="h-4 w-4" />
                              )}
                            </Button>}
                            <ChevronRight className="h-4 w-4 text-muted-foreground" />
                          </div>
                        </div>
                      )
                    })}

                    {hasMore && (
                      <Button
                        variant="outline"
                        className="w-full"
                        onClick={() => fetchHistory(page + 1, searchKeyword)}
                        disabled={historyLoading}
                      >
                        {historyLoading ? (
                          <Loader2 className="h-4 w-4 animate-spin mr-2" />
                        ) : null}
                        加载更多
                      </Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  )
}
