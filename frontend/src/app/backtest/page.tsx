'use client'

import { Suspense } from 'react'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { FlaskConical, Play, Repeat, Target } from 'lucide-react'
import { BacktestForm } from '@/components/backtest/BacktestForm'
import { WalkForwardForm } from '@/components/backtest/WalkForwardForm'
import { CalibrationForm } from '@/components/backtest/CalibrationForm'
import { PageHeader } from '@/components/layout/PageHeader'
import { useSearchParams } from 'next/navigation'
import { symbolFromSearch } from '@/lib/research-links'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

// `useSearchParams` reads the code a holding's link names; the page is rendered on the client for it.
export default function BacktestPage() {
  return (
    <Suspense>
      <BacktestWorkbench />
    </Suspense>
  )
}

function BacktestWorkbench() {
  const params = useSearchParams()
  const defaultSymbol = symbolFromSearch(params) ?? undefined
  return (
    <div className="container max-w-4xl space-y-6 px-4 py-6">
      <DocumentTitle title="个股回测" /><PageHeader
        eyebrow="个股"
        title="个股回测"
        description="一只股票、一个信号：下一根 K 线成交、计入佣金与滑点、期末平仓，结果附完整指标。组合层面的回测在选股策略里。"
        icon={FlaskConical}
      />

      <Tabs key={defaultSymbol} defaultValue="single" className="w-full">
        <TabsList className="grid w-full grid-cols-3">
          <TabsTrigger value="single" className="flex items-center gap-1.5">
            <Play className="h-4 w-4" />
            单次回测
          </TabsTrigger>
          <TabsTrigger value="walkforward" className="flex items-center gap-1.5">
            <Repeat className="h-4 w-4" />
            滚动选参
          </TabsTrigger>
          <TabsTrigger value="calibrate" className="flex items-center gap-1.5">
            <Target className="h-4 w-4" />
            信号校准
          </TabsTrigger>
        </TabsList>
        <TabsContent value="single" className="mt-4">
          <BacktestForm defaultSymbol={defaultSymbol} />
        </TabsContent>
        <TabsContent value="walkforward" className="mt-4">
          <WalkForwardForm defaultSymbol={defaultSymbol} />
        </TabsContent>
        <TabsContent value="calibrate" className="mt-4">
          <CalibrationForm defaultSymbol={defaultSymbol} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
