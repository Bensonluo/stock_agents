// The orders a paper rebalance laid aside under its minimum trade amount, as the backend
// writes them (app/quant/execution/ledger.py). A backtest has always recorded the orders
// its minimum held back; a paper rebalance carries the reading of its own slate: how
// many orders were held back, what they were worth together, and the largest of them.

import { count, isAmount, isObject } from './lot-fit'

// One order the planner drew and laid aside, with the rule that held it.
export interface PaperBlockedOrder {
  symbol: string
  side: 'buy' | 'sell'
  shares: number
  notional: number
  reason: string
}

// The reading of one paper rebalance: `blocked_orders` on a rebalance response and on an
// account's daily-cycle report. Null when the minimum held nothing back; absent on older
// rows. `orders` lists the largest by notional, then by symbol, and `total` counts them all.
export interface PaperBlockedOrders {
  min_trade_notional: number
  total: number
  notional: number
  orders: PaperBlockedOrder[]
}

/** A whole number of orders, none or more. */
function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

/** One row, or null when it has a field missing or of another kind. */
function readRow(raw: unknown): PaperBlockedOrder | null {
  if (!isObject(raw)) return null
  const { symbol, side, shares, notional, reason } = raw
  if (typeof symbol !== 'string' || symbol === '') return null
  if (side !== 'buy' && side !== 'sell') return null
  if (!isCount(shares) || shares === 0) return null
  if (!isAmount(notional) || notional === 0) return null
  if (typeof reason !== 'string' || reason === '') return null
  return { symbol, side, shares, notional, reason }
}

/**
 * The reading as the backend writes it, or null when it is absent or has a field missing
 * or of another kind: it is left out rather than shown half-read. A block that lists no
 * order, or more orders than it counts, does not read either.
 */
export function readPaperBlockedOrders(raw: unknown): PaperBlockedOrders | null {
  if (!isObject(raw)) return null
  const { min_trade_notional, total, notional, orders } = raw
  if (!isAmount(min_trade_notional) || !isAmount(notional)) return null
  if (!isCount(total) || total === 0) return null
  if (!Array.isArray(orders) || orders.length === 0 || orders.length > total) return null
  const rows = orders.map(readRow)
  if (rows.some((row) => row === null)) return null
  return { min_trade_notional, total, notional, orders: rows as PaperBlockedOrder[] }
}

/**
 * The lines of the note on the orders a rebalance held back: its header, then one line
 * on what they were worth together and why none was placed, then one line per order the
 * block lists. Empty without a reading.
 */
export function paperBlockedOrdersLines(reading: PaperBlockedOrders | null): string[] {
  if (reading === null) return []
  const lines = [
    header(reading),
    'They were worth ' +
      money(reading.notional) +
      ' together; each was below the minimum, so none was placed. A sale that closes a position is placed whatever it is worth.',
    ...reading.orders.map(orderLine),
  ]
  const listed = paperBlockedOrdersListedLine(reading)
  if (listed !== '') lines.push(listed)
  return lines
}

/**
 * The note on the orders a rebalance held back in one line, for the row of the daily
 * cycle's report: how many the minimum trade amount held back and what they were worth.
 * '' while there is nothing to state.
 */
export function paperBlockedOrdersLine(reading: PaperBlockedOrders | null): string {
  if (reading === null) return ''
  return `The minimum trade amount of ${plain(reading.min_trade_notional)} held back ${count(reading.total, 'order')} worth ${money(reading.notional)} together.`
}

/**
 * One line per order the block lists, for the row of the daily cycle's report, each
 * named apart from an order the pre-trade risk gate blocked. Empty without a reading.
 */
export function paperBlockedOrderLines(reading: PaperBlockedOrders | null): string[] {
  if (reading === null) return []
  return reading.orders.map((order) => `HELD BACK ${orderLine(order)}`)
}

/** `3 of 25 orders are listed, the largest first.`; '' while the block lists them all. */
export function paperBlockedOrdersListedLine(reading: PaperBlockedOrders | null): string {
  if (reading === null || reading.orders.length >= reading.total) return ''
  return `${reading.orders.length} of ${count(reading.total, 'order')} are listed, the largest first.`
}

function header(reading: PaperBlockedOrders): string {
  return `Orders Held Back · ${count(reading.total, 'order')} below the minimum trade amount of ${plain(reading.min_trade_notional)}`
}

/** `SELL 100 600000 · 300.00`: the order's side, share count, symbol and value. */
function orderLine(order: PaperBlockedOrder): string {
  return `${order.side.toUpperCase()} ${order.shares} ${order.symbol} · ${money(order.notional)}`
}

/** An amount as the minimum is written, with thousands separators and the digits it carries. */
function plain(value: number): string {
  return value.toLocaleString('en-US')
}

/** An amount of money with thousands separators and a fixed two-decimal scale. */
function money(value: number): string {
  return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
