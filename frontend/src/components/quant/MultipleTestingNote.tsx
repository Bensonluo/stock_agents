import { multipleTestingVerdict, readMultipleTesting } from '@/lib/multiple-testing'

interface MultipleTestingNoteProps {
  result: unknown
}

/**
 * The IC tests of one Factor Lab run read as one family. A result that states
 * no reading, or reads no test, shows nothing.
 */
export function MultipleTestingNote({ result }: MultipleTestingNoteProps) {
  const reading = readMultipleTesting(result)
  if (!reading) return null
  return (
    <div role="note" aria-label="Multiple testing" className="rounded-lg border p-3 text-xs space-y-1">
      <p className="font-medium">
        Multiple Testing · {reading.tests} IC tests from {reading.factors} factors, read together at 5% (Bonferroni)
      </p>
      <p className="text-muted-foreground">{multipleTestingVerdict(reading)}</p>
    </div>
  )
}
