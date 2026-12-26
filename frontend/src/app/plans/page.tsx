import { FolderKanban } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { PlanList } from '@/components/plans/PlanList'
import { StrategyExperiment } from '@/components/plans/StrategyExperiment'
import { PlansReadOnlyNotice } from '@/components/plans/PlansReadOnlyNotice'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

export default function PlansPage() {
  return <div className="container max-w-6xl min-w-0 space-y-6 px-4 py-6">
    <DocumentTitle title="研究方案" /><PageHeader eyebrow="投研" title="研究方案" description="保存实验和方案版本，供后续对照。" icon={FolderKanban} />
    <PlansReadOnlyNotice />
    <PlanList />
    <StrategyExperiment />
  </div>
}
