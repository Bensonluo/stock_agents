'use client'

import { useId, useState, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'

type AdvancedSectionProps = {
  /** What the closed section holds, in a few words. */
  summary: string
  children: ReactNode
}

/**
 * The fields a first run can leave at their defaults (trading rules and cost assumptions),
 * closed until a reader asks for them. The fields stay mounted, so a value typed before
 * the section was closed is still the one the run takes.
 */
export function AdvancedSection({ summary, children }: AdvancedSectionProps) {
  const [open, setOpen] = useState(false)
  const bodyId = useId()

  return (
    <div className="rounded-lg border border-dashed border-border">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setOpen((was) => !was)}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm hover:bg-muted/50 rounded-lg transition-colors"
      >
        <span className="font-medium">交易规则与高级选项</span>
        <span className="flex items-center gap-2 text-xs text-muted-foreground">
          {summary}
          <ChevronDown className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : ''}`} />
        </span>
      </button>
      <div id={bodyId} hidden={!open} className="space-y-4 px-4 pb-4 pt-1">
        {children}
      </div>
    </div>
  )
}
