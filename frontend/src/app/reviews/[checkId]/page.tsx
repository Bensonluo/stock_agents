import { DocumentTitle } from '@/components/layout/DocumentTitle'
import { ReviewDetail } from '@/components/reviews/ReviewDetail'

export default async function ReviewPage({ params }: { params: Promise<{ checkId: string }> }) {
  const { checkId } = await params
  return <div className="container max-w-6xl min-w-0 space-y-5 px-4 py-6 break-words"><DocumentTitle title="复查详情" /><ReviewDetail checkId={checkId} /></div>
}
