import type { QuantMembershipMeta } from '@/lib/quant-api'
import { readSectorMissingReason } from '@/lib/quant-universe-types'

interface IndexMembershipNoteProps {
  membership?: QuantMembershipMeta | null
}

/**
 * States where the members of an index universe came from, and that the list is the latest
 * published one rather than point-in-time. A `note`, not a `status`: the two notes beside it
 * already use that role, and each has to stay findable on its own.
 */
export function IndexMembershipNote({ membership }: IndexMembershipNoteProps) {
  if (!membership) return null

  return (
    <div
      role="note"
      aria-label="Index membership"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        Index Universe · {membership.members} members of {membership.index_code} · list dated{' '}
        {membership.as_of ?? 'not published'}
      </div>
      <div>{sectorLine(membership)}</div>
      <div>{membership.caveat}</div>
      {membership.members_stale && (
        <div>
          The member list could not be refreshed ({membership.stale_reason}); the copy used is{' '}
          {membership.cache_age_hours} hours old.
        </div>
      )}
      {membership.sectors_stale && (
        <div>
          The industry classification could not be refreshed ({membership.sector_stale_reason}).
        </div>
      )}
    </div>
  )
}

function sectorLine(membership: QuantMembershipMeta): string {
  if (membership.sector_source === null || membership.sector_coverage === null) {
    const reason = readSectorMissingReason(membership)
    return reason === null
      ? 'No industry classification was available.'
      : `No industry classification was available (${reason}).`
  }
  const industries = membership.sector_count === 1 ? 'industry' : 'industries'
  return (
    `Industry classification: ${Math.round(membership.sector_coverage * 100)}% of them classified ` +
    `into ${membership.sector_count} ${industries}.`
  )
}
