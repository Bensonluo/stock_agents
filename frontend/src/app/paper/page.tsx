'use client'

import { Shield } from 'lucide-react'
import { PaperOMSPanel } from '@/components/quant/PaperOMSPanel'
import { CatalogGate } from '@/components/quant/CatalogGate'
import { PageHeader } from '@/components/layout/PageHeader'
import Link from 'next/link'

export default function PaperPage() {
  return (
    <div className="container max-w-6xl px-4 py-6 space-y-6">
      <PageHeader
        eyebrow="投研"
        title="模拟盘"
        description="现在该持有什么、跟跑得如何:账户按策略的目标持仓记账,每日更新市值与绩效,可随时熔断。模拟账户,不涉及真实资金,不构成投资建议。"
        icon={Shield}
      />

      <CatalogGate>{(catalog) => <PaperOMSPanel catalog={catalog} />}</CatalogGate>

      <p className="text-sm text-muted-foreground">
        账户里的股票想单独细看,回到{' '}
        <Link href="/" className="text-blue-600 hover:underline">
          个股研究
        </Link>{' '}
        发起一次多 Agent 研究报告。
      </p>
    </div>
  )
}
