import { ReviewDetail } from '@/components/reviews/ReviewDetail'

export default async function ReviewPage({ params }: { params: Promise<{ checkId: string }> }) {
  const { checkId } = await params
  return <main className="container max-w-6xl min-w-0 space-y-5 px-4 py-6 break-words"><ReviewDetail checkId={checkId} /></main>
}
