// Pure helpers behind every universe picker: what a research run, a manual rebalance or a
// mandate may trade. Free of React, so the lists are unit-tested on their own.

import type { QuantCatalog, QuantIndexUniverseSpec, QuantMembershipMeta } from '@/lib/quant-api'

/** One entry of a universe picker. */
export interface UniverseOption {
  id: string
  name: string
  market: string
  // A preset lists its symbols in the catalog; an index universe has its members resolved
  // from the provider when the panel is loaded.
  kind: 'preset' | 'index'
}

export interface UniverseOptionGroup {
  kind: UniverseOption['kind']
  label: string
  options: UniverseOption[]
}

const GROUP_LABELS: Record<UniverseOption['kind'], string> = {
  preset: '预设股票池(成分已列出)',
  index: '指数成分股(加载时读取成分)',
}

const MEMBERSHIP_TEXT_KEYS = ['universe', 'index_code', 'caveat'] as const

/** Every universe the catalog names, presets first: the first preset stays the default pick. */
export function universeOptions(catalog: QuantCatalog): UniverseOption[] {
  return [
    ...Object.values(catalog.universes).map((spec) => ({
      id: spec.id,
      name: spec.name_zh ?? spec.name,
      market: spec.market,
      kind: 'preset' as const,
    })),
    ...Object.values(catalog.index_universes ?? {}).map((spec) => ({
      id: spec.id,
      name: spec.name_zh ?? spec.name,
      market: spec.market,
      kind: 'index' as const,
    })),
  ]
}

/**
 * The market of a selected universe, as the catalog states it; `null` for an id it does not name.
 * A form names the money it counts in by it.
 */
export function universeMarket(catalog: QuantCatalog, id: string): string | null {
  return universeOptions(catalog).find((option) => option.id === id)?.market ?? null
}

/** The options under their headings. Only a kind that has entries gets one. */
export function universeGroups(options: UniverseOption[]): UniverseOptionGroup[] {
  const kinds: ReadonlyArray<UniverseOption['kind']> = ['preset', 'index']
  return kinds
    .map((kind) => ({ kind, label: GROUP_LABELS[kind], options: options.filter((o) => o.kind === kind) }))
    .filter((group) => group.options.length > 0)
}

/** The catalog entry of a selected index universe; null for a preset, an unknown id or an older catalog. */
export function indexUniverse(
  catalog: QuantCatalog,
  id: string | null | undefined
): QuantIndexUniverseSpec | null {
  return catalog.index_universes?.[id ?? ''] ?? null
}

/** The membership a rebalance reports in its signal metadata, when it carries a complete one. */
export function membershipInSignalMeta(
  signalMeta: Record<string, unknown> | null | undefined
): QuantMembershipMeta | null {
  const dataMeta = signalMeta?.data_meta
  if (typeof dataMeta !== 'object' || dataMeta === null) return null
  const membership = (dataMeta as Record<string, unknown>).membership
  if (typeof membership !== 'object' || membership === null) return null
  const block = membership as Record<string, unknown>
  const complete =
    typeof block.members === 'number' &&
    MEMBERSHIP_TEXT_KEYS.every((key) => typeof block[key] === 'string')
  return complete ? (block as unknown as QuantMembershipMeta) : null
}
