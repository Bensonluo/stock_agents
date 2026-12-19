type TrackRecordMetrics = Record<string, number | null>

/** The bars the run's Sharpe needs to read as above zero at 95 % confidence. */
export function readMinTrackRecord(metrics: TrackRecordMetrics): number | null {
  const need = metrics.min_track_record_bars
  if (need == null || !Number.isFinite(need) || need < 1) return null
  return need
}

/** The bars of the return stream the Sharpe was read off. */
export function readTrackRecordBars(metrics: TrackRecordMetrics): number | null {
  const have = metrics.track_record_bars
  if (have == null || !Number.isFinite(have) || have < 1) return null
  return have
}

/**
 * States the length needed against the length run: a run at least that long
 * carries a Sharpe that reads above zero; a shorter one states the shortfall.
 */
export function trackRecordReading(metrics: TrackRecordMetrics): string {
  const need = readMinTrackRecord(metrics)
  if (!need) return '—'
  const have = readTrackRecordBars(metrics)
  const needed = Math.ceil(need)
  if (have == null) return `${needed} bars`
  return have >= needed ? `${needed} of ${have} bars` : `${needed} needed, ${have} run`
}
