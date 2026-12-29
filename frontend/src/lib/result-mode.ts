// Which report page a result address names: the mode when the address states one, else read from
// the run id's own prefix (a run of the agent path carries `react-`, a run of the pipeline `workflow-`).
export const resultMode = (threadId: string | null, mode: string | null): 'react' | 'pipeline' => {
  if (mode === 'react' || mode === 'pipeline') return mode
  return threadId?.startsWith('react-') ? 'react' : 'pipeline'
}

// The address of a run's report page, and of its monitor.
export function resultHref(threadId: string) {
  const params = new URLSearchParams({ thread_id: threadId })
  if (resultMode(threadId, null) === 'react') params.set('mode', 'react')
  return `/result?${params.toString()}`
}

export function monitorHref(threadId: string) {
  const params = new URLSearchParams({ thread_id: threadId })
  if (resultMode(threadId, null) === 'react') params.set('mode', 'react')
  return `/monitoring?${params.toString()}`
}

export const runLive = (status?: string) =>
  ['running', 'processing', 'pending', 'queued', 'loading'].includes(status || '')
export const runComplete = (status?: string) =>
  ['completed', 'partial', 'degraded'].includes(status || '')
export const runHref = (run: {thread_id: string; status: string}) =>
  (runLive(run.status) ? monitorHref : resultHref)(run.thread_id)
