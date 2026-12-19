'use client'

import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Loader2, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { QUANT_API, type QuantCatalog } from '@/lib/quant-api'

// Loads the factor and strategy catalog a quant page needs, and states a failed load with a retry.
export function CatalogGate({ children }: { children: (catalog: QuantCatalog) => ReactNode }) {
  const [catalog, setCatalog] = useState<QuantCatalog | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadCatalog = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setCatalog(await QUANT_API.getCatalog())
    } catch (err) {
      setError(err instanceof Error ? err.message : '量化目录加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadCatalog()
  }, [loadCatalog])

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        正在加载因子库与策略目录…
      </div>
    )
  }

  if (error || !catalog) {
    return (
      <div role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 flex items-center justify-between gap-4">
        <span className="text-sm text-destructive">{error}</span>
        <Button type="button" variant="outline" size="sm" onClick={() => void loadCatalog()}>
          <RotateCcw className="h-4 w-4 mr-1.5" />
          重试
        </Button>
      </div>
    )
  }

  return <>{children(catalog)}</>
}
