import { PlanList } from '@/components/plans/PlanList'
import { StrategyExperiment } from '@/components/plans/StrategyExperiment'

export default function PlansPage() {
  return <main className="container max-w-6xl px-4 py-6"><h1>研究方案</h1><p>保存实验和方案版本，供后续对照。</p><PlanList /><StrategyExperiment /></main>
}
