import { PlanDetail } from '@/components/plans/PlanDetail'

export default async function PlanPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  return <main className="container max-w-6xl min-w-0 space-y-6 px-4 py-6 break-words"><PlanDetail id={id} /></main>
}
