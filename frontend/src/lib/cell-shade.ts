// A table cell's background for a signed reading, the way a returns heatmap or an
// IC heatmap shades a cell: deeper with the size of the reading, green when
// positive, red when negative, and unshaded at zero or when nothing is stated.

export function signedShade(value: number | null | undefined, fullStrengthAt: number): string {
  if (value === null || value === undefined || value === 0 || !(fullStrengthAt > 0)) {
    return 'transparent'
  }
  const strength = Math.min(Math.abs(value) / fullStrengthAt, 1)
  const alpha = Math.round((0.12 + 0.5 * strength) * 100) / 100
  return value > 0 ? `rgba(16, 185, 129, ${alpha})` : `rgba(239, 68, 68, ${alpha})`
}
