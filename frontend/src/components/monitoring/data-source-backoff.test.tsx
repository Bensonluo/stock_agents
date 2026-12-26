// @vitest-environment jsdom
import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DataSourceHealthResponse } from '@/lib/monitoring-types'
import type { ProviderBackoffRow } from '@/lib/provider-backoff'
import { DataSourceHealthPanel, sourceSummary } from './DataSourceHealthPanel'

// The note counts down against the clock, so the clock is fixed four minutes before
// a pause is due to end. The backend writes a deadline as wall-clock time in its own
// zone, so that is how the fixtures write it.
const NOW = new Date('2026-10-22T04:00:00Z')
const DUE_IN_4_MINUTES = '2026-10-22T12:04:00+08:00'

function row(overrides: Partial<ProviderBackoffRow> = {}): ProviderBackoffRow {
  return {
    state: 'paused',
    paused_until: DUE_IN_4_MINUTES,
    cooldown_seconds: 300,
    consecutive_failures: 3,
    escalations: 0,
    skipped: 234,
    ...overrides,
  }
}

const OPEN = { state: 'closed', paused_until: null, consecutive_failures: 0 } as const
const PROBING = { state: 'probing', paused_until: null } as const

const SKIPPED_234 = '累计跳过 234 次'
const PAUSED_FOR_4 = '暂停中，约 4 分钟后探测一次'
const DUE = '暂停已到期，下次调用时探测一次'

// A malformed row is passed on as the wire would send it: the panel has to cope with it.
function health(backoff?: Record<string, unknown>): DataSourceHealthResponse {
  const base: DataSourceHealthResponse = { providers: {}, generated_at: '2026-10-22T04:00:00Z' }
  if (backoff === undefined) return base
  return { ...base, backoff: backoff as Record<string, ProviderBackoffRow> }
}

const note = () => screen.getByRole('note', { name: '线路退避' })
const items = () => within(note()).getAllByRole('listitem')
// What one row says, in reading order: its name, its skip count and its status.
const rows = () =>
  items().map((item) => [
    ...Array.from(item.querySelectorAll('span')).map((span) => span.textContent ?? ''),
    item.lastElementChild?.textContent ?? '',
  ])

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(NOW)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

describe('DataSourceHealthPanel data sources', () => {
  afterEach(cleanup)

  it('counts the sources in trouble in the header, and adds nothing while none is', () => {
    expect(sourceSummary({ a: { ok: 1, fallback: 0, fail: 0 }, b: { ok: 0, fallback: 0, fail: 0 } })).toBe(
      '2 个源'
    )
    expect(
      sourceSummary({
        a: { ok: 1, fallback: 0, fail: 0 },
        b: { ok: 0, fallback: 0, fail: 6 },
        c: { ok: 2, fallback: 0, fail: 1 },
        d: { ok: 0, fallback: 0, fail: 3 },
      })
    ).toBe('4 个源 · 不可用 2 · 部分失败 1')
    expect(sourceSummary({})).toBe('0 个源')
  })

  it('names the state of each source in words, beside its dot', () => {
    render(
      <DataSourceHealthPanel
        health={
          {
            providers: {
              'tencent-benchmark': { ok: 6, fallback: 0, fail: 0 },
              'yfinance-hist': { ok: 0, fallback: 0, fail: 6 },
              'sina-us-hist': { ok: 0, fallback: 0, fail: 0 },
            },
          } as unknown as DataSourceHealthResponse
        }
      />
    )
    const sources = screen.getAllByTitle(/^(tencent-benchmark|yfinance-hist|sina-us-hist)$/)
    expect(sources.map((source) => source.nextElementSibling?.textContent)).toEqual([
      '不可用',
      '正常',
      '尚未调用',
    ])
  })
})

describe('DataSourceHealthPanel back-off note', () => {
  it('stays hidden while there is nothing to report', () => {
    const { rerender } = render(<DataSourceHealthPanel health={null} />)
    expect(screen.queryByRole('note')).toBeNull()

    // A backend that predates the provider back-off sends no such key.
    rerender(<DataSourceHealthPanel health={health()} />)
    expect(screen.queryByRole('note')).toBeNull()

    rerender(<DataSourceHealthPanel health={health({})} />)
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('names a paused leg, when it will next be probed, and how many attempts it skipped', () => {
    render(<DataSourceHealthPanel health={health({ 'yfinance-hist': row() })} />)

    expect(note().textContent).toContain('线路退避 · 1 条暂停或探测中')
    expect(rows()).toEqual([['Yahoo 历史行情', SKIPPED_234, PAUSED_FOR_4]])
  })

  it('counts the lengthened pauses, and only when there were some', () => {
    render(<DataSourceHealthPanel health={health({ 'akshare-cn-hist': row({ escalations: 2 }) })} />)

    expect(rows()[0]?.[2]).toBe('暂停中，约 4 分钟后探测一次（已加长 2 次）')
  })

  it('says that a probe is in flight', () => {
    render(<DataSourceHealthPanel health={health({ 'akshare-cn-hist': row(PROBING) })} />)

    expect(rows()).toEqual([['AkShare A 股历史行情', SKIPPED_234, '探测中，已放行一次调用']])
  })

  it('says a pause is over and that the next call will be the probe', () => {
    render(
      <DataSourceHealthPanel health={health({ 'yfinance-hist': row({ paused_until: '2026-10-22T11:59:00+08:00' }) })} />
    )

    expect(rows()).toEqual([['Yahoo 历史行情', SKIPPED_234, DUE]])
  })

  it('reads a pause with no deadline it can read the same way', () => {
    const { rerender } = render(
      <DataSourceHealthPanel health={health({ 'yfinance-hist': row({ paused_until: null }) })} />
    )
    expect(rows()[0]?.[2]).toBe(DUE)

    rerender(<DataSourceHealthPanel health={health({ 'yfinance-hist': row({ paused_until: 'yesterday' }) })} />)
    expect(rows()[0]?.[2]).toBe(DUE)
  })

  it('lists a leg that answers again as recovered', () => {
    render(<DataSourceHealthPanel health={health({ 'yfinance-hist': row(OPEN) })} />)

    expect(note().textContent).toContain('线路退避 · 暂停过的线路已恢复')
    expect(rows()).toEqual([['Yahoo 历史行情', SKIPPED_234, '已恢复']])
  })

  it('lists the held legs before the recovered ones', () => {
    render(
      <DataSourceHealthPanel
        health={health({
          'yfinance-hist': row(OPEN),
          'em-news-cn': row(),
          'tencent-cn-hist': row(OPEN),
          'akshare-cn-hist': row(PROBING),
        })}
      />
    )

    expect(note().textContent).toContain('2 条暂停或探测中')
    expect(rows().map((parts) => parts[0])).toEqual([
      'AkShare A 股历史行情',
      '东方财富 新闻',
      '腾讯 A 股历史行情',
      'Yahoo 历史行情',
    ])
  })

  it('tells a held leg from a recovered one by more than its wording', () => {
    render(<DataSourceHealthPanel health={health({ 'yfinance-hist': row(), 'akshare-cn-hist': row(OPEN) })} />)

    const statuses = items().map((item) => item.lastElementChild)
    expect(statuses[0]).toHaveClass('text-amber-700')
    expect(statuses[1]).toHaveClass('text-muted-foreground')
    expect(statuses[1]).not.toHaveClass('text-amber-700')
  })

  it('rounds the time left up to whole minutes', () => {
    const waits = [
      ['2026-10-22T12:00:30+08:00', '暂停中，不到 1 分钟后探测一次'],
      // Four minutes and a half: a pause just begun still shows its full length.
      ['2026-10-22T12:04:30+08:00', '暂停中，约 5 分钟后探测一次'],
      ['2026-10-22T13:00:00+08:00', '暂停中，约 1 小时后探测一次'],
      ['2026-10-22T13:05:00+08:00', '暂停中，约 1 小时 5 分钟后探测一次'],
      ['2026-10-22T23:00:00+08:00', '暂停中，约 11 小时后探测一次'],
    ] as const
    waits.forEach(([paused_until, status], index) => {
      const { unmount } = render(
        <DataSourceHealthPanel health={health({ 'yfinance-hist': row({ paused_until }) })} />
      )

      expect(rows()[0]?.[2], `deadline #${index}`).toBe(status)
      unmount()
    })
  })

  it('leaves out a row it cannot read and counts only the ones it shows', () => {
    render(
      <DataSourceHealthPanel
        health={health({
          'akshare-cn-hist': row(),
          'yfinance-hist': { ...row(), skipped: '234' },
          'tencent-cn-hist': null,
        })}
      />
    )

    expect(note().textContent).toContain('1 条暂停或探测中')
    expect(rows()).toEqual([['AkShare A 股历史行情', SKIPPED_234, PAUSED_FOR_4]])
  })

  it('explains the mechanism in one line', () => {
    render(<DataSourceHealthPanel health={health({ 'yfinance-hist': row() })} />)

    expect(note().textContent).toContain(
      '连续遇到限流或连接错误的线路会被暂停，到期后放行一次探测；期间由后续线路兜底。'
    )
  })

  it('leaves the provider list as it was', () => {
    render(
      <DataSourceHealthPanel
        health={{
          ...health({ 'yfinance-hist': row() }),
          providers: {
            'tencent-cn-hist': {
              total_calls: 299,
              ok: 299,
              fail: 0,
              fallback: 0,
              last_ok_at: '2026-10-22T04:00:00+08:00',
              last_error: null,
              last_error_at: null,
            },
          },
        }}
      />
    )

    expect(screen.getByText('数据源健康')).toBeInTheDocument()
    expect(screen.getByText('成功 299')).toBeInTheDocument()
    expect(screen.getByText(/^上次成功 /)).toBeInTheDocument()
    expect(screen.getByText('进程内计数，重启后清零')).toBeInTheDocument()
  })
})

describe('DataSourceHealthPanel row order', () => {
  afterEach(cleanup)

  it('lists the sources in trouble first, each group in the order the response names', () => {
    render(
      <DataSourceHealthPanel
        health={
          {
            providers: {
              fine: { ok: 9, fallback: 0, fail: 0 },
              partly: { ok: 1, fallback: 0, fail: 7 },
              idle: { ok: 0, fallback: 0, fail: 0 },
              gone: { ok: 0, fallback: 0, fail: 13 },
            },
            generated_at: '2026-10-22T04:00:00Z',
          } as unknown as DataSourceHealthResponse
        }
      />
    )
    expect(Array.from(screen.getAllByTitle(/^(fine|partly|idle|gone)$/), (n) => n.getAttribute('title'))).toEqual([
      'gone',
      'partly',
      'fine',
      'idle',
    ])
  })
})
