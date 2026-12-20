import { NotebookPen } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { ReviewsIndex } from '@/components/reviews/ReviewsIndex'

export default function ReviewsPage() {
  return <main className="container max-w-6xl min-w-0 space-y-6 px-4 py-6">
    <PageHeader eyebrow="投研" title="复盘" description="回看判断变化、月度摘要与已确认的研究偏好。" icon={NotebookPen} />
    <ReviewsIndex />
  </main>
}
