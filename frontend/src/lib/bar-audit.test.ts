import { describe, expect, it } from 'vitest'
import { readBarAudit } from './bar-audit'

// An audit block as the backend writes it.
const FOUND = {
  checked_bars: 142075,
  beyond_limit: 7,
  symbols: 5,
  examples: [
    { symbol: '600009', date: '2024-05-06', field: 'close', move_pct: -52.1, limit_pct: 10.0 },
    { symbol: '000002', date: '2024-08-01', field: 'low', move_pct: -33.3, limit_pct: 10.0 },
  ],
  unaudited_first_bars: 5,
  rule: 'Each bar from the sixth of a history is held to its board\'s daily price limit',
}

describe('readBarAudit', () => {
  it('reads what the audit found, with the bars it names', () => {
    expect(readBarAudit(FOUND)).toEqual({
      beyondLimit: 7,
      symbols: 5,
      examples: [
        { symbol: '600009', date: '2024-05-06', field: 'close', movePct: -52.1, limitPct: 10.0 },
        { symbol: '000002', date: '2024-08-01', field: 'low', movePct: -33.3, limitPct: 10.0 },
      ],
    })
  })

  it('states nothing for a clean load', () => {
    expect(readBarAudit({ ...FOUND, beyond_limit: 0, symbols: 0, examples: [] })).toBeNull()
  })

  it('states nothing for a load without an audit, or one that does not read', () => {
    const unreadable = [null, undefined, 'x', [], {}, { beyond_limit: '7', symbols: 5 }]
    for (const raw of unreadable) expect(readBarAudit(raw)).toBeNull()
  })

  it('keeps the counts when a named bar does not read, and leaves that bar out', () => {
    const reading = readBarAudit({ ...FOUND, examples: [{ symbol: '600009' }, null, ...FOUND.examples] })
    expect(reading?.examples.map((example) => example.symbol)).toEqual(['600009', '000002'])
    expect(reading?.beyondLimit).toBe(7)
  })
})
