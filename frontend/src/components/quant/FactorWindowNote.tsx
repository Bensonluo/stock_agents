import { factorWindowLines, factorWindowTitle, readFactorWindow } from '@/lib/factor-window'

interface FactorWindowNoteProps {
  result: unknown
}

/**
 * The factors that need more bars than the window held. A result in which every
 * factor fits shows nothing.
 */
export function FactorWindowNote({ result }: FactorWindowNoteProps) {
  const reading = readFactorWindow(result)
  if (!reading) return null
  return (
    <div role="note" aria-label="Factor window too short" className="rounded-lg border p-3 text-xs space-y-1">
      <p className="font-medium">{factorWindowTitle(reading)}</p>
      {factorWindowLines(reading).map((line) => (
        <p key={line} className="text-muted-foreground">
          {line}
        </p>
      ))}
    </div>
  )
}
