'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { API } from '@/lib/utils'
import { loadErrorZh } from '@/lib/api-error'
import type { DataSourceHealthResponse } from '@/lib/utils'

export function useDataSourceHealth() {
  const [health, setHealth] = useState<DataSourceHealthResponse | null>(null)
  // The sentence a reader gets when no snapshot was ever reached; null once one was.
  const [failure, setFailure] = useState<string | null>(null)
  const held = useRef<DataSourceHealthResponse | null>(null)
  useEffect(() => {
    held.current = health
  }, [health])
  const fetchHealth = useCallback(async () => {
    try {
      setHealth(await API.getDataSourceHealth())
      setFailure(null)
    } catch (error) {
      // A snapshot already held stays on screen; without one the panel must not read as empty.
      if (held.current === null) setFailure(loadErrorZh(error, '加载数据源健康失败'))
    }
  }, [])
  return { health, failure, fetchHealth }
}
