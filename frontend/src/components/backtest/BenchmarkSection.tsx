import { readBenchmarkReading } from '@/lib/benchmark-reading'
import { formatSignedPercent } from '@/lib/format'
import { MetricCardGroups } from '@/components/quant/MetricCardGroups'
import { benchmarkGroups } from '@/components/quant/benchmarkGroups'

interface BenchmarkSectionProps {
  benchmark: unknown
}

function signed(value: number | null): string {
  return value === null ? '—' : formatSignedPercent(value, 2)
}

/**
 * The run read against the benchmark the request named: the benchmark's own
 * return and the run's excess over it, then the cards a quant result states
 * under `vs Benchmark`.
 */
export function BenchmarkSection({ benchmark }: BenchmarkSectionProps) {
  const reading = readBenchmarkReading(benchmark)
  if (reading === null) return null

  if (reading.unavailable) {
    return (
      <p className="text-sm text-muted-foreground">
        基准 {reading.symbol} 没有取到行情,本次回测未与基准对照
      </p>
    )
  }

  const relative = benchmarkGroups({
    beta: reading.beta,
    alpha_annualized: reading.alpha,
    upside_capture: reading.upsideCapture,
    downside_capture: reading.downsideCapture,
    tracking_error: reading.trackingError,
    information_ratio: reading.informationRatio,
    capture_ratio: reading.captureRatio,
    batting_average: reading.battingAverage,
    benchmark_correlation: reading.correlation,
    benchmark_r_squared: reading.rSquared,
    benchmark_max_drawdown: reading.benchmarkMaxDrawdown,
    drawdown_reduction: reading.drawdownReduction,
  })
  const [movement, ...rest] = relative
  const groups = rest.map((group) => ({
    ...group,
    // `vs Benchmark` names the subject in its own title; this takes the symbol.
    // The page states the benchmark's rolling windows in its `Rolling Window`
    // group, so here the group is the fall alone.
    title: group.title.replace('Benchmark Fall & Windows', `${reading.symbol} Fall`),
  }))
  return (
    <MetricCardGroups
      columns="grid-cols-2 lg:grid-cols-3"
      groups={[
        {
          title: `vs ${reading.symbol}`,
          cards: [
            { label: 'Benchmark Return', value: signed(reading.totalReturn) },
            { label: 'Excess', value: signed(reading.excess) },
            ...(movement ? movement.cards : []),
          ],
        },
        ...groups,
      ]}
    />
  )
}
