'use client'

import { useCallback, useEffect, useState } from 'react'
import { BarChart3, Loader2, Repeat, RotateCcw, Shield, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { QUANT_API, type QuantCatalog } from '@/lib/quant-api'
import { FactorLabPanel } from '@/components/quant/FactorLabPanel'
import { MultiStrategyPanel } from '@/components/quant/MultiStrategyPanel'
import { WalkForwardPanel } from '@/components/quant/WalkForwardPanel'
import { PaperOMSPanel } from '@/components/quant/PaperOMSPanel'

export default function QuantWorkbenchPage() {
  const [catalog, setCatalog] = useState<QuantCatalog | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadCatalog = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await QUANT_API.getCatalog()
      setCatalog(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Quant Studio catalog')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadCatalog()
  }, [loadCatalog])

  return (
    <div className="container mx-auto max-w-6xl px-4 py-6 space-y-6">
      <div className="text-center space-y-2 pt-2">
        <div className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 shadow-lg shadow-blue-600/20">
          <SlidersHorizontal className="h-6 w-6 text-white" />
        </div>
        <h1 className="text-3xl font-bold tracking-tight">Quant Studio</h1>
        <p className="text-sm text-muted-foreground max-w-2xl mx-auto">
          Multi-strategy, multi-factor low-frequency quantitative research, purged walk-forward validation, and paper OMS workbench. For research and simulation only; not investment advice.
        </p>
      </div>

      {loading && (
        <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading factor library and strategy catalog...
        </div>
      )}

      {!loading && error && (
        <div role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 flex items-center justify-between gap-4">
          <span className="text-sm text-destructive">{error}</span>
          <Button type="button" variant="outline" size="sm" onClick={() => void loadCatalog()}>
            <RotateCcw className="h-4 w-4 mr-1.5" />
            Retry
          </Button>
        </div>
      )}

      {!loading && catalog && (
        <Tabs defaultValue="backtest" className="w-full">
          <TabsList className="grid w-full grid-cols-2 sm:grid-cols-4 h-auto">
            <TabsTrigger value="backtest" className="flex items-center gap-1.5 py-2">
              <BarChart3 className="h-4 w-4" />
              Multi-Strategy
            </TabsTrigger>
            <TabsTrigger value="factors" className="flex items-center gap-1.5 py-2">
              <SlidersHorizontal className="h-4 w-4" />
              Factor Lab
            </TabsTrigger>
            <TabsTrigger value="walkforward" className="flex items-center gap-1.5 py-2">
              <Repeat className="h-4 w-4" />
              Walk-Forward
            </TabsTrigger>
            <TabsTrigger value="oms" className="flex items-center gap-1.5 py-2">
              <Shield className="h-4 w-4" />
              Paper OMS
            </TabsTrigger>
          </TabsList>

          <TabsContent value="backtest" className="mt-4">
            <MultiStrategyPanel catalog={catalog} />
          </TabsContent>
          <TabsContent value="factors" className="mt-4">
            <FactorLabPanel catalog={catalog} />
          </TabsContent>
          <TabsContent value="walkforward" className="mt-4">
            <WalkForwardPanel catalog={catalog} />
          </TabsContent>
          <TabsContent value="oms" className="mt-4">
            <PaperOMSPanel catalog={catalog} />
          </TabsContent>
        </Tabs>
      )}
    </div>
  )
}
