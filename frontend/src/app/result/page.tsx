'use client'

import { Suspense, useState } from 'react'
import { useSearchParams } from 'next/navigation'
import { ReactResultPage } from '@/components/result/ReactResultPage'
import { PipelineResultPage } from '@/components/result/PipelineResultPage'
import { Loader2 } from 'lucide-react'
import { resultMode } from '@/lib/result-mode'
import { DocumentTitle, tabSubject } from '@/components/layout/DocumentTitle'

function ResultPage() {
  const searchParams = useSearchParams()
  const threadId = searchParams.get('thread_id')
  const mode = searchParams.get('mode')
  const [reactSymbols, setReactSymbols] = useState<string[] | null>(null)
  const [pipelineSymbols, setPipelineSymbols] = useState<string[] | null>(null)

  if (resultMode(threadId, mode) === 'react' && threadId) {
    return <><DocumentTitle title="研究报告" subject={tabSubject(reactSymbols)} /><ReactResultPage threadId={threadId} onSymbols={setReactSymbols} /></>
  }

  return <><DocumentTitle title="研究报告" subject={tabSubject(pipelineSymbols)} /><PipelineResultPage threadId={threadId} onSymbols={setPipelineSymbols} /></>
}

export default function ResultPageWrapper() {
  return (
    <>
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
