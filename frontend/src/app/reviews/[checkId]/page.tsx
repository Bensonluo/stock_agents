import { ReviewDetail } from '@/components/reviews/ReviewDetail'

export default async function ReviewPage({ params }: { params: Promise<{ checkId: string }> }) {
  const { checkId } = await params
  return <main className="mx-auto max-w-6xl space-y-4 p-4"><ReviewDetail checkId={checkId} /></main>
}
