/** One chosen item as the picker buttons state it: a key, a name and its description. */
export interface ChosenItem {
  key: string
  name?: string
  description?: string
}

/**
 * The items a reader has chosen from a row of buttons, each with the description the button
 * states on hover: a hover text is out of reach on a phone, so it is written here too.
 */
export function ChosenDescriptions({ label, items }: { label: string; items: ChosenItem[] }) {
  if (items.length === 0) return null
  return (
    <ul aria-label={label} className="space-y-1.5 rounded-md border border-border bg-muted/40 px-3 py-2.5 text-xs text-muted-foreground">
      {items.map((item) => (
        <li key={item.key}>
          <span className="font-medium text-foreground">{item.name ?? item.key}</span>
          {item.description && ` · ${item.description}`}
        </li>
      ))}
    </ul>
  )
}
