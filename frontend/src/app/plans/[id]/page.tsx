import { PlanDetail } from '@/components/plans/PlanDetail'

export default async function PlanPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  return <main className="container max-w-6xl px-4 py-6"><PlanDetail id={id} /></main>
}
