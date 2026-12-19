'use client'

import { Label } from '@/components/ui/label'
import type { QuantCatalog } from '@/lib/quant-api'
import { indexUniverse, universeGroups, universeOptions, type UniverseOption } from './universe-options'

interface UniverseSelectProps {
  id: string
  label: string
  value: string
  onValue: (value: string) => void
  catalog: QuantCatalog
  // A leading option with an empty value, shown while nothing is picked.
  placeholder?: string
  // A picker that trades several markets names the market after each universe.
  showMarket?: boolean
  // A subset of the catalog's universes, e.g. those of one account's market.
  options?: UniverseOption[]
  // A form whose fields keep a tighter label gap than the research panels (the paper OMS one).
  dense?: boolean
}

const SELECT_CLASS = 'flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm'
const HINT_CLASS = 'text-xs text-muted-foreground'
const LABEL_GAP = { panel: 'space-y-1.5', dense: 'space-y-1' } as const

/** The universe picker shared by every panel: presets and index universes, each under its heading. */
export function UniverseSelect({
  id,
  label,
  value,
  onValue,
  catalog,
  placeholder,
  showMarket = false,
  options,
  dense = false,
}: UniverseSelectProps) {
  const groups = universeGroups(options ?? universeOptions(catalog))
  // An index universe lists no symbols, so what it is has to be said next to its name.
  const selected = indexUniverse(catalog, value)
  const hintId = selected ? `${id}-hint` : undefined

  return (
    <div className={dense ? LABEL_GAP.dense : LABEL_GAP.panel}>
      <Label htmlFor={id}>{label}</Label>
      <select
        id={id}
        value={value}
        aria-describedby={hintId}
        onChange={(e) => onValue(e.target.value)}
        className={SELECT_CLASS}
      >
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {groups.map((group) =>
          // One kind only: there is nothing to tell apart, so no heading is added.
          groups.length === 1 ? (
            group.options.map((option) => (
              <option key={option.id} value={option.id}>
                {optionText(option, showMarket)}
              </option>
            ))
          ) : (
            <optgroup key={group.kind} label={group.label}>
              {group.options.map((option) => (
                <option key={option.id} value={option.id}>
                  {optionText(option, showMarket)}
                </option>
              ))}
            </optgroup>
          )
        )}
      </select>
      {selected && (
        <p id={hintId} className={HINT_CLASS}>
          {selected.description_zh ?? selected.description} {selected.caveat_zh ?? selected.caveat}
        </p>
      )}
    </div>
  )
}

function optionText(option: UniverseOption, showMarket: boolean): string {
  // `us` and `cn` are read in words; a market this build does not list keeps its code.
  const MARKETS: ReadonlyMap<string, string> = new Map([
    ['us', '美股'],
    ['cn', 'A 股'],
  ])
  return showMarket ? `${option.name} (${MARKETS.get(option.market) ?? option.market.toUpperCase()})` : option.name
}
