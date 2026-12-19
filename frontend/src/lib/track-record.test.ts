import { describe, expect, it } from 'vitest'

import { readMinTrackRecord, readTrackRecordBars, trackRecordReading } from './track-record'

describe('track record reading', () => {
  it('states the needed length against the length run', () => {
    expect(trackRecordReading({ min_track_record_bars: 272.4, track_record_bars: 504 })).toBe(
      '273 of 504 bars',
    )
  })

  it('states the shortfall when the run is shorter than needed', () => {
    expect(trackRecordReading({ min_track_record_bars: 272.4, track_record_bars: 120 })).toBe(
      '273 needed, 120 run',
    )
  })

  it('reads a run exactly as long as needed as long enough', () => {
    expect(trackRecordReading({ min_track_record_bars: 120, track_record_bars: 120 })).toBe(
      '120 of 120 bars',
    )
  })

  it('states the needed length alone when the result states no run length', () => {
    expect(trackRecordReading({ min_track_record_bars: 60 })).toBe('60 bars')
  })

  it('states nothing when the result states no needed length', () => {
    expect(trackRecordReading({ min_track_record_bars: null, track_record_bars: 120 })).toBe('—')
    expect(readMinTrackRecord({ min_track_record_bars: Number.NaN })).toBeNull()
    expect(trackRecordReading({ min_track_record_bars: Number.NaN, track_record_bars: 120 })).toBe(
      '—',
    )
    expect(readTrackRecordBars({ track_record_bars: 0 })).toBeNull()
  })
})
