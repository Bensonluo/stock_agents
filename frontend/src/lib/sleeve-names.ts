/** Reads a result's sleeve key as the name a page states it under. */
export type SleeveNamer = (key: string) => string

/** The namer a surface uses when it holds no catalog: every key reads as itself. */
export const keyAsName: SleeveNamer = (key) => key

/**
 * Reads a sleeve key as the strategy's catalog name, the Chinese one when the catalog
 * states it, and as the key itself when the catalog does not carry it.
 */
export function sleeveNamer(strategies: ReadonlyArray<{ id: string; name: string; name_zh?: string }> | null | undefined): SleeveNamer {
  const names = new Map(
    strategies?.map((s) => [s.id, s.name_zh ?? s.name] as [string, string]),
  )
  return (key) => names.get(key) ?? key
}

// The reasons a strategy gives for naming no target, as the backend states them.
const INACTIVE_REASON_ZH: Readonly<Record<string, string>> = {
  insufficient_history: '历史长度不够',
  missing_fundamentals: '缺少基本面数据',
}

/** Reads an inactive-sleeve reason in Chinese, a reason it does not know as the backend states it. */
export function inactiveReasonZh(reason: string): string {
  return INACTIVE_REASON_ZH[reason] ?? reason
}
