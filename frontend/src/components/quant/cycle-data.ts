// Pure helpers behind the daily cycle's report: what an account's `signal_meta` states
// about the data the day's marks and orders were built on. Free of React, so the lines
// are unit-tested on their own.

import { readBarAudit, type BarAuditExample } from '@/lib/bar-audit'
import { backoffLegs } from '@/lib/provider-backoff'
import { unpricedTailLine } from '@/lib/unpriced-tail'
import { readSectorMissingReason } from '@/lib/quant-universe-types'
import { membershipInSignalMeta } from './universe-options'

// A row names at most this many items, of a list the count covers: what was not loaded,
// the legs the back-off skipped, the names without filings.
export const MAX_NAMED = 4

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`
}

/** ` (+N more)`, appended to a list that was cut at `MAX_NAMED`. */
function moreSuffix(total: number, named: number): string {
  const more = total - named
  return more > 0 ? ` (+${more} more)` : ''
}

/** The first `MAX_NAMED` of a list that reads, each through `read`; one that does not is left out. */
function named<T>(raw: unknown, read: (item: unknown) => T | null): T[] {
  if (!Array.isArray(raw)) return []
  return raw.flatMap((item) => {
    const value = read(item)
    return value === null ? [] : [value]
  }).slice(0, MAX_NAMED)
}

/** The load's data block a report carries in its signal metadata, or null without one. */
function dataMetaIn(signalMeta: Record<string, unknown> | null | undefined): Record<string, unknown> | null {
  const dataMeta = signalMeta?.data_meta
  return isObject(dataMeta) ? dataMeta : null
}

/** ` · 485 bars to 2026-12-04`: each part only where the load reported it. */
function span(dataMeta: Record<string, unknown>): string {
  const bars = isCount(dataMeta.bars) ? ` ${count(dataMeta.bars, 'bar')}` : ''
  const end = typeof dataMeta.end === 'string' ? ` to ${dataMeta.end}` : ''
  return bars === '' && end === '' ? '' : ` ·${bars}${end}`
}

/** The names that were not loaded: how many against every name asked, then a few with their reasons. */
function notLoadedLines(dataMeta: Record<string, unknown>): string[] {
  const loaded = dataMeta.loaded_count
  const failed = dataMeta.failed_count
  if (!isCount(loaded) || !isCount(failed) || failed === 0) return []
  const lines = [`History loaded for ${loaded} of ${count(loaded + failed, 'name')}${span(dataMeta)}`]
  const examples = named(dataMeta.failed_examples, (item) => {
    if (!isObject(item) || typeof item.symbol !== 'string' || typeof item.reason !== 'string') return null
    return `${item.symbol} (${item.reason})`
  })
  if (examples.length > 0) {
    lines.push(`Not loaded: ${examples.join(', ')}${moreSuffix(failed, examples.length)}`)
  }
  return lines
}

/**
 * What the provider back-off skipped in this load, in one line. A leg counts only for
 * the attempts this load skipped: one still held when the load ended, with nothing
 * skipped in it, did not touch the day's data.
 */
function backoffLine(backoff: unknown): string {
  const legs = backoffLegs(backoff).filter((leg) => leg.skipped > 0)
  if (legs.length === 0) return ''
  const namedLegs = legs.slice(0, MAX_NAMED)
  const skipped = legs.reduce((sum, leg) => sum + leg.skipped, 0)
  const more = legs.length - namedLegs.length
  const list = namedLegs.map((leg) => `${leg.name} ${leg.skipped}`).join(', ')
  return (
    `Provider back-off: ${count(skipped, 'attempt')} skipped in this load (${list}` +
    `${more > 0 ? `; +${count(more, 'more leg')}` : ''}); ` +
    'for those symbols the history chain went on to its later legs.'
  )
}

/** `600009 2024-05-06 close -52.1%`: one bar, with its move signed. */
function auditExampleText(example: BarAuditExample): string {
  const sign = example.movePct > 0 ? '+' : ''
  return `${example.symbol} ${example.date} ${example.field} ${sign}${example.movePct}%`
}

/**
 * The bars of the load that lie outside their board's daily price limit, in one line; '' while
 * the load found none or states no audit. The audit states and repairs nothing: the line says so.
 */
function auditLine(dataMeta: Record<string, unknown>): string {
  const audit = readBarAudit(dataMeta.bar_audit)
  if (audit === null) return ''
  const named = audit.examples.slice(0, MAX_NAMED).map(auditExampleText)
  const list = named.length > 0 ? ` (${named.join(', ')}${moreSuffix(audit.beyondLimit, named.length)})` : ''
  return (
    `Price moves beyond the board's daily limit: ${count(audit.beyondLimit, 'bar')} in ` +
    `${count(audit.symbols, 'name')}${list}; nothing was changed on the audit's word.`
  )
}

/** The CN fundamentals of the load while a name is without its filings or its market cap; '' otherwise. */
function fundamentalsLine(dataMeta: Record<string, unknown>): string {
  const raw = dataMeta.fundamentals
  if (!isObject(raw)) return ''
  const loaded = raw.loaded_count
  const failed = raw.failed_count
  if (!isCount(loaded) || !isCount(failed)) return ''
  if (loaded === 0) {
    return (
      "No CN fundamental filings matched this account's universe; " +
      'fundamental-only sleeves stay in cash rather than falling back to price signals.'
    )
  }
  const total = loaded + failed
  const caps = raw.market_caps_count
  const capsShort = isCount(caps) && caps < total
  if (failed === 0 && !capsShort) return ''
  const parts = [`filings for ${loaded} of ${count(total, 'name')}`]
  if (isCount(caps)) parts.push(`market caps for ${caps} of ${count(total, 'name')}`)
  const without = named(raw.failed_examples, (item) => (typeof item === 'string' ? item : null))
  if (without.length > 0) parts.push(`none for: ${without.join(', ')}${moreSuffix(failed, without.length)}`)
  return `CN fundamentals: ${parts.join(' · ')}`
}

/**
 * A member list or an industry classification that could not be refreshed, and a classification
 * that was missing, in the membership note's words.
 */
function staleLines(signalMeta: Record<string, unknown> | null | undefined): string[] {
  const membership = membershipInSignalMeta(signalMeta)
  if (membership === null) return []
  const lines: string[] = []
  if (membership.members_stale) {
    lines.push(
      `The member list could not be refreshed (${membership.stale_reason}); ` +
        `the copy used is ${membership.cache_age_hours} hours old.`
    )
  }
  if (membership.sectors_stale) {
    lines.push(`The industry classification could not be refreshed (${membership.sector_stale_reason}).`)
  }
  const missing = readSectorMissingReason(membership)
  if (membership.sector_source === null && missing !== null) {
    lines.push(`No industry classification was available (${missing}).`)
  }
  return lines
}

/**
 * The lines an account's row states about the data its day was built on, most
 * important first: the names that were not loaded, the attempts the provider
 * back-off skipped, fundamental filings that are short, bars outside their board's price limit, trailing bars left out for carrying no price, and a member or industry
 * list that is stale. Empty while the load left nothing to state, so a row reads as
 * it did before the cycle carried data facts, and a row that predates them reads
 * the same.
 */
export function cycleDataLines(signalMeta: Record<string, unknown> | null | undefined): string[] {
  const dataMeta = dataMetaIn(signalMeta)
  if (dataMeta === null) return []
  return [
    ...notLoadedLines(dataMeta),
    backoffLine(dataMeta.provider_backoff),
    fundamentalsLine(dataMeta),
    auditLine(dataMeta),
    unpricedTailLine(dataMeta),
    ...staleLines(signalMeta),
  ].filter((line): line is string => line !== '')
}
