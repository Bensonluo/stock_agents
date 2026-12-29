'use client'

import { useEffect, useState } from 'react'
import { research, type Workspace } from '@/lib/research-api'
import { RotateCcw } from 'lucide-react'
import { Notice } from '@/components/ui/notice'
import { Button } from '@/components/ui/button'
import { ReadOnlyNotice } from '@/components/tracking/ReadOnlyNotice'

type WorkspaceState = { workspace: Workspace | null; error: string | null; retry: () => void }
export function useWorkspace(enabled = true): WorkspaceState {
  const [workspace, setWorkspace] = useState<Workspace | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Bumped by a retry, so the request runs again.
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    setError(null)
    if (enabled) research.workspace().then(value => { if (live) { if (value) setWorkspace(value); else setError('无法读取工作区状态') } }).catch(() => { if (live) setError('无法读取工作区状态') })
    return () => { live = false }
  }, [enabled, attempt])
  return { workspace, error, retry: () => setAttempt(n => n + 1) }
}
export function WorkspaceNotice({ workspace, error, retry }: WorkspaceState) {
  if (error)
    return (
      <Notice
        tone="error"
        role="alert"
        action={
          <Button type="button" variant="outline" size="sm" onClick={retry}>
            <RotateCcw className="h-3.5 w-3.5" />
            重试
          </Button>
        }
      >
        {error}
      </Notice>
    )
  if (workspace && !workspace.writable) return <ReadOnlyNotice from="watchlist" what="跟踪、待办、方案和组合都不能新增" />
  return null
}
