'use client'

import { Suspense } from 'react'
import { useSearchParams } from 'next/navigation'
import { ReactResultPage } from '@/components/result/ReactResultPage'
import { PipelineResultPage } from '@/components/result/PipelineResultPage'
import { Loader2 } from 'lucide-react'
import { resultMode } from '@/lib/result-mode'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

function ResultPage() {
  const searchParams = useSearchParams()
  const threadId = searchParams.get('thread_id')
  const mode = searchParams.get('mode')

  if (resultMode(threadId, mode) === 'react' && threadId) {
    return <ReactResultPage threadId={threadId} />
  }

  return <PipelineResultPage threadId={threadId} />
}

export default function ResultPageWrapper() {
  return (
    <>
    <DocumentTitle title="研究报告" />
    <Suspense fallback={
      <div className="min-h-screen bg-gradient-to-b from-slate-50 to-white flex items-center justify-center">
        <Loader2 className="h-10 w-10 animate-spin text-blue-500" />
      </div>
    }>
      <ResultPage />
    </Suspense>
    </>
  )
}
