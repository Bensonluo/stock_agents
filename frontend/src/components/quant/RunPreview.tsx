'use client'

import Link from 'next/link'
import { Card, CardContent } from '@/components/ui/card'

interface RunPreviewProps {
  // Stated before a first run and gone once a result, a failure or a run in progress takes its place.
  show: boolean
  children: React.ReactNode
}

/** What a panel's result will hold, said in the empty place the result takes after a run. */
export function RunPreview({ show, children }: RunPreviewProps) {
  if (!show) return null
  return (
    <Card data-testid="run-preview">
      <CardContent className="py-4 text-sm text-muted-foreground">
        <span className="font-medium text-foreground">运行后这里会给出:</span> {children}
        <Link className="mt-2 block text-primary underline" href="/demo/strategy?from=quant">查看合成数据示例</Link>
      </CardContent>
    </Card>
  )
}
