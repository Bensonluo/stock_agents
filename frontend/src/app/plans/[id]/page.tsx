import { DocumentTitle } from '@/components/layout/DocumentTitle'
import { PlanDetail } from '@/components/plans/PlanDetail'

export default async function PlanPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  return <div className="container max-w-6xl min-w-0 space-y-6 px-4 py-6 break-words"><DocumentTitle title="研究方案" /><PlanDetail id={id} /></div>
}
