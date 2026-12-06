import { describe, expect, it } from 'vitest'
import { readOrderRuleFields, readRunRules, runRulesLines, type RunRules } from './run-rules'

// The five fields as a run states them, with none of the rules on and with all of them.
const NONE = {
  turnover_deadband: 0,
  min_trade_notional: 0,
  cash_buffer_pct: 0,
  fit_target_to_capital: false,
  fit_max_weight: 0.25,
}
const PAPER = { ...NONE, turnover_deadband: 0.01, min_trade_notional: 500, cash_buffer_pct: 0.01, fit_target_to_capital: true }

const linesOf = (raw: unknown): string[] => runRulesLines(readRunRules(raw) as RunRules)

describe('readRunRules', () => {
  it('reads the five fields a run states', () => {
    expect(readRunRules(PAPER)).toEqual({
      turnoverDeadband: 0.01,
      minTradeNotional: 500,
      cashBufferPct: 0.01,
      fitTargetToCapital: true,
      fitMaxWeight: 0.25,
    })
  })

  it('leaves out a statement it cannot read whole', () => {
    const unreadable: unknown[] = [
      undefined,
      null,
      'rules',
      [],
      {},
      { ...PAPER, min_trade_notional: '500' },
      { ...PAPER, turnover_deadband: -0.01 },
      { ...PAPER, cash_buffer_pct: Number.NaN },
      // The engine's own bound: a buffer of the whole equity is not a buffer.
      { ...PAPER, cash_buffer_pct: 1 },
      { ...PAPER, fit_target_to_capital: 'yes' },
      { ...PAPER, fit_max_weight: 0 },
      { ...PAPER, fit_max_weight: 1.5 },
    ]
    for (const raw of unreadable) {
      expect(readRunRules(raw)).toBeNull()
    }
  })
})

describe('runRulesLines', () => {
  it('says none applied for a run held to no rule', () => {
    expect(linesOf(NONE)).toEqual([
      'Order Rules · none applied',
      'No turnover deadband, no minimum trade amount, no cash buffer, and the target was not fitted to the equity.',
    ])
  })

  it('states each rule a run was held to', () => {
    expect(linesOf(PAPER)).toEqual([
      'Order Rules · 4 of 4 applied',
      'Turnover deadband 1.00%',
      'Minimum trade amount 500',
      'Cash buffer 1.00% of equity',
      'Capital fit on, at most 25.00% of equity per name',
    ])
  })

  it('counts the rules applied and names the ones that were not', () => {
    expect(linesOf({ ...NONE, min_trade_notional: 2000 })).toEqual([
      'Order Rules · 1 of 4 applied',
      'Turnover deadband none',
      'Minimum trade amount 2,000',
      'Cash buffer none',
      'Capital fit off',
    ])
  })
})

describe('readOrderRuleFields', () => {
  it('reads the three fields a form holds', () => {
    expect(readOrderRuleFields({ turnoverDeadband: '0.005', minTrade: '500', cashBuffer: '0.01' })).toEqual({
      turnoverDeadband: 0.005,
      minTrade: 500,
      cashBuffer: 0.01,
    })
    expect(readOrderRuleFields({ turnoverDeadband: '0', minTrade: '0', cashBuffer: '0' })).toEqual({
      turnoverDeadband: 0,
      minTrade: 0,
      cashBuffer: 0,
    })
  })

  it('takes the edges of the deadband as the backend takes them', () => {
    const none = readOrderRuleFields({ turnoverDeadband: '0', minTrade: '0', cashBuffer: '0' })
    const widest = readOrderRuleFields({ turnoverDeadband: '0.25', minTrade: '0', cashBuffer: '0' })

    expect(none).toEqual({ turnoverDeadband: 0, minTrade: 0, cashBuffer: 0 })
    expect(widest).toEqual({ turnoverDeadband: 0.25, minTrade: 0, cashBuffer: 0 })
  })

  it('names the field a form cannot send', () => {
    const deadband = 'Turnover deadband must be at least 0 and at most 0.25.'
    const minimum = 'Minimum trade amount must be 0 or more.'
    const buffer = 'Cash buffer must be at least 0 and below 1.'
    expect(readOrderRuleFields({ turnoverDeadband: '', minTrade: '0', cashBuffer: '0' })).toBe(deadband)
    expect(readOrderRuleFields({ turnoverDeadband: '-0.01', minTrade: '0', cashBuffer: '0' })).toBe(
      deadband
    )
    expect(readOrderRuleFields({ turnoverDeadband: '0.3', minTrade: '0', cashBuffer: '0' })).toBe(deadband)
    expect(readOrderRuleFields({ turnoverDeadband: '0', minTrade: '', cashBuffer: '0' })).toBe(minimum)
    expect(readOrderRuleFields({ turnoverDeadband: '0', minTrade: '-1', cashBuffer: '0' })).toBe(minimum)
    expect(readOrderRuleFields({ turnoverDeadband: '0', minTrade: '0', cashBuffer: '1' })).toBe(buffer)
    expect(readOrderRuleFields({ turnoverDeadband: '0', minTrade: '0', cashBuffer: '-0.01' })).toBe(buffer)
    expect(readOrderRuleFields({ turnoverDeadband: '0', minTrade: '0', cashBuffer: '' })).toBe(buffer)
  })
})
