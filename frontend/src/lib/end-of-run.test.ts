import { describe, expect, it } from 'vitest'
import { endOfRunLines, readEndOfRun } from './end-of-run'

function result(target: Record<string, number>, book: Record<string, number>) {
  return { latest_target: target, latest_weights: book }
}

describe('readEndOfRun', () => {
  it('reads the two totals of a run', () => {
    expect(readEndOfRun(result({ A: 0.5, B: 0.3 }, { A: 0.46, B: 0.2 }))).toEqual({
      targetInvested: 0.8,
      bookInvested: 0.66,
      targetTraded: null,
    })
  })

  it('states nothing when the book and the target are less than a point apart', () => {
    expect(readEndOfRun(result({ A: 0.5 }, { A: 0.495 }))).toBeNull()
    expect(readEndOfRun(result({ A: 0.5 }, { A: 0.48 }))).not.toBeNull()
  })

  it('reads whether the run traded its last target, and claims nothing when it does not say', () => {
    const book = { A: 0.2 }
    expect(readEndOfRun({ ...result({ A: 0.6 }, book), latest_target_executed: false })?.targetTraded).toBe(
      false
    )
    expect(readEndOfRun({ ...result({ A: 0.6 }, book), latest_target_executed: true })?.targetTraded).toBe(
      true
    )
    expect(readEndOfRun({ ...result({ A: 0.6 }, book), latest_target_executed: 'no' })?.targetTraded).toBeNull()
  })

  it('reads the book above the target the same way', () => {
    expect(readEndOfRun(result({ A: 0.4 }, { A: 0.6 }))).toEqual({
      targetInvested: 0.4,
      bookInvested: 0.6,
      targetTraded: null,
    })
  })

  it.each([
    undefined,
    null,
    'run',
    {},
    { latest_weights: { A: 0.5 } },
    { latest_target: { A: 0.5 }, latest_weights: null },
    { latest_target: { A: 0.5 }, latest_weights: { A: -0.2 } },
    { latest_target: { A: 1.5 }, latest_weights: { A: 0.5 } },
    { latest_target: { A: Number.NaN }, latest_weights: { A: 0.5 } },
    { latest_target: { A: 0.5 }, latest_weights: { A: '0.5' } },
  ])('reads nothing from %j', (raw) => {
    expect(readEndOfRun(raw)).toBeNull()
  })

  it('forgives rounding that carries a total a little past one', () => {
    expect(readEndOfRun(result({ A: 0.5004, B: 0.5002 }, { A: 0.5 }))?.targetInvested).toBe(1)
  })

  it('reads both totals empty as nothing to state', () => {
    expect(readEndOfRun(result({}, {}))).toBeNull()
  })
})

describe('endOfRunLines', () => {
  it('says the run ended before the target trades, when it did', () => {
    expect(endOfRunLines({ targetInvested: 0.43, bookInvested: 0.71, targetTraded: false })).toEqual([
      'End of Run · Target 43% invested · Book 71% held',
      'The run ended before the bar this target trades on: the book is the one the rebalance before ' +
        'built, after drift. A paper desk’s live signal reads this target.',
    ])
  })

  it('names drift and lots when the target was traded', () => {
    expect(endOfRunLines({ targetInvested: 0.8, bookInvested: 0.66, targetTraded: true })[1]).toBe(
      'The target is the run’s last row before the order rules; the book is what that rebalance left ' +
        'the account holding at the last close, after drift and the whole lots that kept part of it out.'
    )
  })

  it('states the two totals and what tells them apart', () => {
    expect(endOfRunLines({ targetInvested: 0.9236, bookInvested: 0.8484, targetTraded: null })).toEqual([
      'End of Run · Target 92% invested · Book 85% held',
      'The target is the run’s last row before the order rules; the book is what the account held at the last close.',
    ])
  })
})
