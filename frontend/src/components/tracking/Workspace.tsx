'use client'

import { useEffect, useState } from 'react'
import { research, type Workspace } from '@/lib/research-api'

type WorkspaceState = { workspace: Workspace | null; error: string | null }
export function useWorkspace(enabled = true): WorkspaceState {
  const [workspace, setWorkspace] = useState<Workspace | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    if (enabled) research.workspace().then(value => { if (live) { if (value) setWorkspace(value); else setError('无法读取工作区状态') } }).catch(() => { if (live) setError('无法读取工作区状态') })
    return () => { live = false }
  }, [enabled])
  return { workspace, error }
}
export function WorkspaceNotice({ workspace, error }: WorkspaceState) {
  if (error) return <p role="alert">{error}</p>
  if (workspace && !workspace.writable) return <p role="status">个人写入在共享环境关闭；本地单人试用请在 .env 设置 RESEARCH_WORKSPACE_MODE=single</p>
  return null
}
