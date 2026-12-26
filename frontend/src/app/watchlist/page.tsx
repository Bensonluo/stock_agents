import { Eye } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { WatchlistView } from '@/components/tracking/WatchlistView'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

export default function WatchlistPage() {
  return <div className="container max-w-6xl min-w-0 space-y-6 px-4 py-6"><DocumentTitle title="我的跟踪" /><PageHeader eyebrow="个股" title="我的跟踪" description="保存理由与观察条件，回看后续证据。" icon={Eye} /><WatchlistView /></div>
}
