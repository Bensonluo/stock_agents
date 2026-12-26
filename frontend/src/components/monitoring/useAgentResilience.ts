'use client'

import { useCallback, useRef, useState } from 'react'
import { API } from '@/lib/utils'
import { loadErrorZh } from '@/lib/api-error'
import type {
  SystemHealth, CircuitBreakersResponse, RetryStatsResponse, TimeoutStatsResponse,
} from '@/lib/utils'

export interface ResilienceSnapshot {
  health: SystemHealth
  breakers: CircuitBreakersResponse
  retry: RetryStatsResponse
  timeouts: TimeoutStatsResponse
}

// Self-contained 10s polling: these are process-level counters that do not
// depend on the selected workflow, and firing four monitoring endpoints every
// 1s (the workflow poll cadence) would be chatty. On any fetch error the last
// snapshot stays — this panel is a side channel, never the primary view.
export function useAgentResilience() {
  const [snapshot, setSnapshot] = useState<ResilienceSnapshot | null>(null)
  // The sentence a reader gets when no snapshot was ever reached; null once one was.
  const [failure, setFailure] = useState<string | null>(null)
  const reached = useRef(false)
  const fetchSnapshot = useCallback(async () => {
    try {
      const [health, breakers, retry, timeouts] = await Promise.all([
        API.getHealth(),
        API.getCircuitBreakers(),
        API.getRetryStats(),
        API.getTimeoutStats(),
      ])
      setSnapshot({ health, breakers, retry, timeouts })
      reached.current = true
      setFailure(null)
    } catch (error) {
      // A snapshot already held stays on screen; without one the panel must not read as empty.
      if (!reached.current) setFailure(loadErrorZh(error, '加载智能体运行状态失败'))
    }
  }, [])
  return { snapshot, failure, fetchSnapshot }
}
