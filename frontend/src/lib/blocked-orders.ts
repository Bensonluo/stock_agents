// The orders a paper rebalance laid aside under its minimum trade amount, as the backend
// writes them (app/quant/execution/ledger.py). A backtest has always recorded the orders
// its minimum held back; a paper rebalance carries the reading of its own slate: how
// many orders were held back, what they were worth together, and the largest of them.

import { isAmount, isObject } from './lot-fit'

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
    `合计 ${money(reading.notional)};每笔都低于最小交易金额,所以没有下单。平掉持仓的卖出单不论金额多少都会下单。`,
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
  return `最小交易金额 ${plain(reading.min_trade_notional)} 拦下 ${reading.total} 笔订单,合计 ${money(reading.notional)}。`
}

/**
 * One line per order the block lists, for the row of the daily cycle's report, each
 * named apart from an order the pre-trade risk gate blocked. Empty without a reading.
 */
export function paperBlockedOrderLines(reading: PaperBlockedOrders | null): string[] {
  if (reading === null) return []
  return reading.orders.map((order) => `被拦下:${orderLine(order)}`)
}

/** How many orders are listed of the whole, in Chinese; '' while the block lists them all. */
export function paperBlockedOrdersListedLine(reading: PaperBlockedOrders | null): string {
  if (reading === null || reading.orders.length >= reading.total) return ''
  return `共 ${reading.total} 笔,列出 ${reading.orders.length} 笔,按金额从大到小。`
}

function header(reading: PaperBlockedOrders): string {
  return `被最小交易金额拦下的订单 · ${reading.total} 笔(最小交易金额 ${plain(reading.min_trade_notional)})`
}

/** `卖出 100 股 600000 · 300.00`: the order's side, share count, symbol and value. */
function orderLine(order: PaperBlockedOrder): string {
  return `${order.side === 'buy' ? '买入' : '卖出'} ${order.shares} 股 ${order.symbol} · ${money(order.notional)}`
}

/** An amount as the minimum is written, with thousands separators and the digits it carries. */
function plain(value: number): string {
  return value.toLocaleString('en-US')
}

/** An amount of money with thousands separators and a fixed two-decimal scale. */
function money(value: number): string {
  return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
