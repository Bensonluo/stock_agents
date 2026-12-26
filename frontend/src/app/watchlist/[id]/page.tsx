'use client'

import { useParams } from 'next/navigation'
import { Eye } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { TrackingDetail } from '@/components/tracking/TrackingDetail'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

export default function TrackingPage() {
  const params = useParams<{ id: string }>()
  return <div className="container max-w-4xl min-w-0 space-y-6 px-4 py-6 break-words"><DocumentTitle title="跟踪详情" /><PageHeader eyebrow="我的跟踪" title="跟踪详情" description="对照原预期与可比事实，记录自己的复查。" icon={Eye} /><TrackingDetail id={params.id} /></div>
}
