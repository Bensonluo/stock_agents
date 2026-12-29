import Link from 'next/link'
import { AlertCircle, ArrowLeft, FileQuestion, History, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

/**
 * The card a report page shows when it could not read its run: what happened,
 * and the ways forward. A retry is offered only when asking again can change
 * the answer (a record that is missing or failed stays so).
 */
// The agent route states a missing run in English; it is read in Chinese here.
const MISSING_RUN = 'Analysis not found or still processing'

export function ReportLoadFailure({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const missing = message === MISSING_RUN || message === 'Analysis not found' || /未找到|未指定/.test(message)
  return (
    // Sits inside the layout's main; a missing record is a fact, not a fault, so it is not drawn as one.
    <div className="p-6">
      <div className="max-w-md mx-auto">
        <Card className={missing ? 'border-slate-200 bg-white' : 'border-red-200 bg-red-50'}>
          <CardContent className="p-6 text-center">
            {missing
              ? <FileQuestion className="h-12 w-12 text-slate-500 mx-auto mb-4" aria-hidden />
              : <AlertCircle className="h-12 w-12 text-red-500 mx-auto mb-4" aria-hidden />}
            <h1 className="text-lg font-semibold mb-2 {missing ? 'text-slate-900' : 'text-red-700'}">{missing ? '没有找到这份报告' : '加载失败'}</h1>
            <p className={missing ? 'text-slate-700 mb-6 break-words' : 'text-red-700 mb-6 break-words'}>{message === MISSING_RUN ? '没有找到这份报告，或者它还在运行中。' : message}</p>
            <div className="flex flex-wrap items-center justify-center gap-2">
              {onRetry && (
                <Button onClick={onRetry}>
                  <RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />
                  重试
                </Button>
              )}
              <Button variant={onRetry ? 'outline' : 'default'} asChild>
                <Link href="/"><ArrowLeft className="h-4 w-4 mr-1.5" aria-hidden />开始新分析</Link>
              </Button>
              <Button variant="outline" asChild>
                <Link href="/history"><History className="h-4 w-4 mr-1.5" aria-hidden />查看历史记录</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
