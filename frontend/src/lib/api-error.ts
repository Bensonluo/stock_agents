// Shared error-message extraction for the API client's !response.ok
// branches (iteration 142).
//
// The backend speaks two error dialects and the client must read both:
// - HTTPException(status, "message") → { detail: "message" } (string) —
//   engine semantic rejections mapped to 422, service-layer errors.
// - pydantic v2 validation failures → { detail: [{type, loc, msg}, ...] }
//   (array) — model-level constraint violations.
// Before this module the client's methods each picked their own subset of
// that contract (most threw a generic English string discarding the body,
// the rest only read string details), so backend rejections surfaced in
// form error boxes as opaque 'Backtest failed'-style messages.

function extractDetailMessages(detail: unknown): string[] {
  if (!Array.isArray(detail)) return []
  const messages: string[] = []
  for (const member of detail) {
    if (member && typeof member === 'object' && 'msg' in member) {
      const msg = (member as { msg: unknown }).msg
      if (typeof msg === 'string' && msg.length > 0) messages.push(msg)
    }
  }
  return messages
}

/**
 * Extract the most informative message a failed response can offer:
 * gate statuses (429/503) → friendly Chinese copy with the Retry-After
 * wait → string detail → pydantic array-detail msgs joined with '; ' →
 * body.message → `${fallback} (HTTP ${status})` when the body says
 * nothing usable (including non-JSON bodies, e.g. a proxy's empty 502).
 */
export async function apiErrorMessage(response: Response, fallback: string): Promise<string> {
  // The resilience gates answer with English one-liners (rate limiter 429
  // since iteration 169, capacity gate 503 since iteration 170). The UI is
  // Chinese — map these two statuses to friendly copy instead of relaying
  // the raw detail, carrying the Retry-After wait when the header is usable.
  if (response.status === 429) {
    const wait = Number(response.headers.get('retry-after'))
    return Number.isFinite(wait) && wait > 0
      ? `请求过于频繁，请 ${wait} 秒后再试`
      : '请求过于频繁，请稍后再试'
  }
  if (response.status === 503) {
    return '服务器繁忙，请稍后再试'
  }

  let body: unknown
  try {
    body = await response.json()
  } catch {
    body = null
  }
  if (body !== null && typeof body === 'object') {
    const { detail, message } = body as { detail?: unknown; message?: unknown }
    if (typeof detail === 'string' && detail.length > 0) return detail
    const detailMessages = extractDetailMessages(detail)
    if (detailMessages.length > 0) return detailMessages.join('; ')
    if (typeof message === 'string' && message.length > 0) return message
  }
  return `${fallback} (HTTP ${response.status})`
}

// The browser's own words for a request that never reached the server: fetch rejects
// with a TypeError whose message is the engine's ('Failed to fetch' in Chrome, 'Load
// failed' in Safari), which says nothing to a reader.
const NOT_REACHED = /fetch|network|load failed/i

/** What a page says when its request never reached the backend. */
export const BACKEND_UNREACHABLE = '连接不上后端服务，请确认服务已启动后重试。'

/**
 * A request that never reached the backend is reported in the reader's words at the
 * client, so every page that reads through one of these wrappers states it the same way.
 * fetch rejects with a TypeError alone; anything else is thrown on as it came.
 */
export async function fetchOrUnreachable(input: string, init?: RequestInit): Promise<Response> {
  try {
    // The visitor cookie is only needed by report reads, runs and follow-ups.
    const report = /\/api\/(?:agent|analysis|history|monitor|monitoring|research\/reports)(?:[/?]|$)/.test(input.split('?')[0])
    return await fetch(input, report ? { credentials: 'include', ...init } : init)
  } catch (error) {
    if (error instanceof TypeError) throw new Error(BACKEND_UNREACHABLE)
    throw error
  }
}

// The backtest engines state their refusals in English. A refusal the reader can act on
// is restated here; one this does not know is shown as the backend stated it.
const NO_DATA = /^No data (?:available|found) for (\S+?)(?: in \S+\.\.\S+)?$/

/** A backtest refusal in the reader's words: what fell short and what to change. */
export function backtestErrorZh(message: string): string {
  const text = message.trim()
  const noData = NO_DATA.exec(text)
  if (noData) {
    return `没有取到 ${noData[1]} 这段日期的行情，换一个代码或放宽日期后再试。`
  }
  const known: Record<string, string> = {
    'not enough data for one train+test window':
      '这段日期里的行情不够跑一个训练窗口加一个测试窗口。',
    'train_bars and test_bars must be positive': '训练窗口和测试窗口的根数要填正数。',
  }
  return known[text] ?? message
}

/** The message a failed load shows: a request that never reached the server, else the error's own. */
export function loadErrorZh(error: unknown, fallback: string): string {
  if (error instanceof TypeError && NOT_REACHED.test(error.message)) {
    return BACKEND_UNREACHABLE
  }
  return error instanceof Error && error.message ? error.message : fallback
}
