import { describe, expect, it } from 'vitest'
import {
  paperBlockedOrderLines,
  paperBlockedOrdersLine,
  paperBlockedOrdersLines,
  readPaperBlockedOrders,
  type PaperBlockedOrders,
} from './blocked-orders'

// A rebalance that laid aside three orders under a minimum of 500, as the backend
// writes the reading.
const READING: PaperBlockedOrders = {
  min_trade_notional: 500,
  total: 3,
  notional: 1234.56,
  orders: [
    { symbol: '600000', side: 'sell', shares: 100, notional: 300, reason: 'min_trade_notional' },
    { symbol: '000858', side: 'buy', shares: 40, notional: 480, reason: 'min_trade_notional' },
    { symbol: '600036', side: 'sell', shares: 130, notional: 454.56, reason: 'min_trade_notional' },
  ],
}

const ORDER = READING.orders[0]

describe('readPaperBlockedOrders', () => {
  it('reads a reading as the backend writes it', () => {
    expect(readPaperBlockedOrders(READING)).toEqual(READING)
  })

  it('reads nothing from an absent reading or one that is not a block', () => {
    for (const absent of [undefined, null, 3, 'held back', [], { orders: [] }]) {
      expect(readPaperBlockedOrders(absent)).toBeNull()
    }
  })

  it('reads nothing from a block with a field missing or of another kind', () => {
    const blocks = [
      { ...READING, min_trade_notional: undefined },
      { ...READING, min_trade_notional: '500' },
      { ...READING, min_trade_notional: -1 },
      { ...READING, notional: undefined },
      { ...READING, notional: Number.NaN },
      { ...READING, total: undefined },
      { ...READING, total: 2.5 },
      { ...READING, total: 0 },
      { ...READING, orders: undefined },
      { ...READING, orders: {} },
    ]
    for (const block of blocks) {
      expect(readPaperBlockedOrders(block)).toBeNull()
    }
  })

  it('reads nothing from a block whose rows do not agree with its total', () => {
    // Nothing was held back, so there is nothing to list.
    expect(readPaperBlockedOrders({ ...READING, total: 0, orders: [] })).toBeNull()
    expect(readPaperBlockedOrders({ ...READING, orders: [] })).toBeNull()
    // More orders listed than the block counts.
    expect(readPaperBlockedOrders({ ...READING, total: 2 })).toBeNull()
  })

  it('reads nothing from a block with a row missing a field or of another kind', () => {
    const rows = [
      { ...ORDER, symbol: undefined },
      { ...ORDER, symbol: 600000 },
      { ...ORDER, side: 'hold' },
      { ...ORDER, shares: undefined },
      { ...ORDER, shares: 100.5 },
      { ...ORDER, shares: 0 },
      { ...ORDER, notional: undefined },
      { ...ORDER, notional: '300' },
      { ...ORDER, notional: 0 },
      { ...ORDER, reason: undefined },
      null,
      'SELL 100 600000',
    ]
    for (const row of rows) {
      expect(readPaperBlockedOrders({ ...READING, orders: [row] })).toBeNull()
    }
  })
})

describe('paperBlockedOrdersLines', () => {
  it('states the orders held back, what they were worth together, and each one', () => {
    expect(paperBlockedOrdersLines(READING)).toEqual([
      'Orders Held Back · 3 orders below the minimum trade amount of 500',
      'They were worth 1,234.56 together; each was below the minimum, so none was placed. A sale that closes a position is placed whatever it is worth.',
      'SELL 100 600000 · 300.00',
      'BUY 40 000858 · 480.00',
      'SELL 130 600036 · 454.56',
    ])
  })

  it('states one order in the singular', () => {
    const lines = paperBlockedOrdersLines({ ...READING, total: 1, notional: 300, orders: [ORDER] })

    expect(lines[0]).toBe('Orders Held Back · 1 order below the minimum trade amount of 500')
  })

  it('states how many of the orders it lists when the block lists a part of them', () => {
    const lines = paperBlockedOrdersLines({ ...READING, total: 25 })

    expect(lines.at(-1)).toBe('3 of 25 orders are listed, the largest first.')
  })

  it('is empty without a reading', () => {
    expect(paperBlockedOrdersLines(null)).toEqual([])
  })
})

describe('paperBlockedOrdersLine', () => {
  it('states in one line what the minimum trade amount held back', () => {
    expect(paperBlockedOrdersLine(READING)).toBe(
      'The minimum trade amount of 500 held back 3 orders worth 1,234.56 together.'
    )
  })

  it('states one order in the singular', () => {
    const reading = { ...READING, total: 1, notional: 300, orders: [ORDER] }

    expect(paperBlockedOrdersLine(reading)).toBe(
      'The minimum trade amount of 500 held back 1 order worth 300.00 together.'
    )
  })

  it('is empty without a reading', () => {
    expect(paperBlockedOrdersLine(null)).toBe('')
  })
})

describe('paperBlockedOrderLines', () => {
  it('names each order the block lists, told apart from an order the risk gate blocked', () => {
    expect(paperBlockedOrderLines(READING)).toEqual([
      'HELD BACK SELL 100 600000 · 300.00',
      'HELD BACK BUY 40 000858 · 480.00',
      'HELD BACK SELL 130 600036 · 454.56',
    ])
  })

  it('is empty without a reading', () => {
    expect(paperBlockedOrderLines(null)).toEqual([])
  })
})
