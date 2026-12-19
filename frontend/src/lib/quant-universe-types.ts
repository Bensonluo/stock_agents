// Mirrors the index universes of GET /api/quant/catalog and the "membership" block a panel's
// data_meta carries when it was loaded from one (app/quant/data/universe.py).

/** An index universe as the catalog lists it. It carries no members: they are resolved when a panel is loaded. */
export interface QuantIndexUniverseSpec {
  id: string
  name: string
  // The name the page shows, stated by the catalog; absent, the English `name` is shown.
  name_zh?: string
  market: string
  description: string
  // The description and the caveat in Chinese; absent, the English ones are shown.
  description_zh?: string
  benchmark: string
  index_code: string
  point_in_time: boolean
  caveat: string
  caveat_zh?: string
}

/** Where the members of an index universe came from, as the load reports it. */
export interface QuantMembershipMeta {
  universe: string
  index_code: string
  source: string
  as_of: string | null
  point_in_time: boolean
  members: number
  fetched_at: string
  cache_age_hours: number
  members_stale: boolean
  stale_reason: string | null
  sector_source: string | null
  sector_fetched_at: string | null
  sector_coverage: number | null
  sector_count: number
  sector_collisions: number
  industries_answered: number | null
  sectors_stale: boolean
  sector_stale_reason: string | null
  /** Why the load ended with no industry classification at all; absent when none was, and on rows stored before it existed. */
  sector_missing_reason?: string | null
  caveat: string
}

/** The reason a load ended with no industry classification, when the load states one as text. */
export function readSectorMissingReason(membership: QuantMembershipMeta): string | null {
  const raw = (membership as { sector_missing_reason?: unknown }).sector_missing_reason
  return typeof raw === 'string' && raw.trim().length > 0 ? raw : null
}
