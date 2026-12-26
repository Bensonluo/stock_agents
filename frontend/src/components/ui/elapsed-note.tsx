'use client'

import { useEffect, useState } from 'react'

/**
 * How long a run has been going, stated under the button that started it. The backend
 * reports no share of the work, so this counts time alone and estimates nothing. The
 * line keeps its height when idle, so the form below it does not move when a run starts.
 * It is not a live region: a count that changes every second would be announced every second.
 */
export function ElapsedNote({ active }: { active: boolean }) {
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    if (!active) {
      setSeconds(0)
      return
    }
    const started = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [active])

  return (
    <p className="min-h-[1.25rem] text-xs text-muted-foreground">
      {active ? `已用时 ${seconds} 秒。日期区间长、参数多时会慢一些。` : ''}
    </p>
  )
}
