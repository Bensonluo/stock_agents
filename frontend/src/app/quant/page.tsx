'use client'

import { BarChart3, Repeat, SlidersHorizontal } from 'lucide-react'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { FactorLabPanel } from '@/components/quant/FactorLabPanel'
import { MultiStrategyPanel } from '@/components/quant/MultiStrategyPanel'
import { WalkForwardPanel } from '@/components/quant/WalkForwardPanel'
import { ResearchDraft, useResearchTabs } from '@/components/quant/ResearchDraft'
import { CatalogGate } from '@/components/quant/CatalogGate'
import { PageHeader } from '@/components/layout/PageHeader'
import Link from 'next/link'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

export default function QuantWorkbenchPage() {
  const { active, context, change, source } = useResearchTabs()
  return (
    <div className="container max-w-6xl px-4 py-6 space-y-6">
      <DocumentTitle title="选股策略" /><PageHeader
        eyebrow="投研"
        title="选股策略"
        description="一套选股方法管不管用：先看因子能否区分涨跌，再做组合回测，最后用滚动前推检验看它在没见过的行情里是否站得住。仅供研究与模拟，不构成投资建议。"
        icon={SlidersHorizontal}
      />

      <CatalogGate>
        {(catalog) => (
          <ResearchDraft.Provider value={context}>
          <Tabs value={active} onValueChange={change} className="w-full">
            <TabsList className="grid w-full grid-cols-3 h-auto">
              <TabsTrigger value="factors" className="flex items-center gap-1.5 py-2">
                <SlidersHorizontal className="h-4 w-4" />
                因子检验
              </TabsTrigger>
              <TabsTrigger value="backtest" className="flex items-center gap-1.5 py-2">
                <BarChart3 className="h-4 w-4" />
                组合回测
              </TabsTrigger>
              <TabsTrigger value="walkforward" className="flex items-center gap-1.5 py-2">
                <Repeat className="h-4 w-4" />
                滚动前推检验
              </TabsTrigger>
            </TabsList>
            {source && <p role="status" className="mt-3 text-sm text-muted-foreground">
              初始条件来自{source}，各页签独立保留。{active === 'factors' || source.startsWith('因子') ? '仅沿用股票范围和历史窗口。' : '已沿用股票范围、区间、资金、频率、成本和下单限制。'}
            </p>}

            <TabsContent forceMount style={{ display: active === 'factors' ? undefined : 'none' }} value="factors" className="mt-4">
              <FactorLabPanel catalog={catalog} />
            </TabsContent>
            <TabsContent forceMount style={{ display: active === 'backtest' ? undefined : 'none' }} value="backtest" className="mt-4">
              <MultiStrategyPanel catalog={catalog} />
            </TabsContent>
            <TabsContent forceMount style={{ display: active === 'walkforward' ? undefined : 'none' }} value="walkforward" className="mt-4">
              <WalkForwardPanel catalog={catalog} />
            </TabsContent>
          </Tabs>
          </ResearchDraft.Provider>
        )}
      </CatalogGate>

      <p className="text-sm text-muted-foreground">
        检验通过的方法可以放进{' '}
        <Link href="/paper" className="text-blue-600 hover:underline">
          模拟盘
        </Link>{' '}
        按日跟跑，看它实际会持有什么。
      </p>
    </div>
  )
}
