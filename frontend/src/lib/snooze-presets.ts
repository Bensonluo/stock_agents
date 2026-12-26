// Snooze presets in the manner of a mail client's snooze menu: a few named
// moments, each resolved to a local wall-clock time the field still shows, so the
// reader can see and change what a click chose.

export const SNOOZE_PRESETS = [
  ['tomorrow', '明天 09:00'],
  ['next_week', '下周一 09:00'],
  ['week', '一周后'],
] as const
export type SnoozePreset = (typeof SNOOZE_PRESETS)[number][0]

const pad = (n: number) => String(n).padStart(2, '0')

/** A moment in the text a `datetime-local` field reads (`YYYY-MM-DDTHH:mm`, local time). */
export function toLocalInput(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** Nine in the morning on the day a preset names; `null` for a preset it does not know. */
export function snoozeAt(preset: SnoozePreset, now: Date = new Date()): string | null {
  const morning = (days: number, hour = 9) => {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days)
    day.setHours(hour, 0, 0, 0)
    return toLocalInput(day)
  }
  switch (preset) {
    case 'tomorrow': return morning(1)
    case 'next_week': return morning(((8 - now.getDay()) % 7) || 7)
    case 'week': return morning(7)
    default: return null
  }
}
