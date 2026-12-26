'use client'

import { ReadOnlyNotice } from '@/components/tracking/ReadOnlyNotice'
import { useWorkspace } from '@/components/tracking/Workspace'

/** Stated once above the plan list, so a reader meets the reason before the shelf and the form it closes. */
export function PlansReadOnlyNotice() {
  const { workspace } = useWorkspace()
  if (workspace && !workspace.writable) return <ReadOnlyNotice what="方案和策略实验不能新建" />
  return null
}
