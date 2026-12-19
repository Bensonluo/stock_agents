// Which report page a result address names: the mode when the address states one, else read from
// the run id's own prefix (a run of the agent path carries `react-`, a run of the pipeline `workflow-`).
export const resultMode = (threadId: string | null, mode: string | null): 'react' | 'pipeline' => {
  if (mode === 'react' || mode === 'pipeline') return mode
  return threadId?.startsWith('react-') ? 'react' : 'pipeline'
}
