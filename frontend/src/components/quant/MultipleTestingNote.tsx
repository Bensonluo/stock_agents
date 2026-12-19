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
    <div role="note" aria-label="多重检验" className="rounded-lg border p-3 text-xs space-y-1">
      <p className="font-medium">
        多重检验 · {reading.factors} 个因子的 {reading.tests} 项 IC 检验,合并按 5%(Bonferroni)读取
      </p>
      <p className="text-muted-foreground">{multipleTestingVerdict(reading)}</p>
    </div>
  )
}
