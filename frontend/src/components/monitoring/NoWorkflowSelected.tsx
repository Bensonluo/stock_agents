'use client'

import { useEffect } from 'react'
import { Activity } from 'lucide-react'
import { useRouter } from 'next/navigation'
import { Card, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { useDataSourceHealth } from './useDataSourceHealth'
import { DataSourceHealthPanel } from './DataSourceHealthPanel'
import { AgentHealthPanel } from './AgentHealthPanel'
import { PageHeader } from '@/components/layout/PageHeader'

/* No workflow selected — the health panel is global (process-wide provider
 * counters), so it stays useful here. No other data flows on this branch,
 * so the panel drives its own lightweight 10s polling. */
export function NoWorkflowSelected() {
  const router = useRouter()
  const { health: dataSourceHealth, failure: dataSourceFailure, fetchHealth: fetchDataSourceHealth } =
    useDataSourceHealth()

  useEffect(() => {
    fetchDataSourceHealth()
    const interval = setInterval(fetchDataSourceHealth, 10000)
    return () => clearInterval(interval)
  }, [fetchDataSourceHealth])

  return (
    <div className="max-w-4xl mx-auto p-6 space-y-6">
      <PageHeader eyebrow="个股" title="研究监控" description="从一个运行记录进入这里，查看它的进度、数据源和智能体状态。" icon={Activity} />
      <Card>
        <CardContent className="p-8 text-center">
          <p className="text-muted-foreground">未选择工作流</p>
          <Button className="mt-4" onClick={() => router.push('/')}>
            开始新分析
          </Button>
        </CardContent>
      </Card>
      <DataSourceHealthPanel
        health={dataSourceHealth}
        failure={dataSourceHealth ? null : dataSourceFailure}
        onRetry={fetchDataSourceHealth}
      />
      <AgentHealthPanel />
    </div>
  )
}
