'use client'

import { useState, type ReactNode } from 'react'
import { Loader2, Save, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  MAX_CUSTOM_SYMBOLS,
  weightFreeAllocationMethods,
  type PaperMandate,
  type QuantCatalog,
} from '@/lib/quant-api'
import { formFromMandate, mandateUniverseOptions, type MandateFormState } from './automation-format'
import { UniverseSelect } from './UniverseSelect'

export interface MandateEditorProps {
  catalog: QuantCatalog
  market: string
  // The mandate as stored on the server. The form is rebuilt whenever its content changes.
  mandate: PaperMandate | null
  busy: boolean
  onSave: (form: MandateFormState) => void
  onRemove: () => void
}

const SELECT_CLASS = 'flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm'

export function MandateEditor(props: MandateEditorProps) {
  // Keyed by content: a mandate saved here, or edited elsewhere and reloaded, rebuilds the
  // form from what the server stores, while unrelated account refreshes keep unsaved edits.
  return <MandateForm key={JSON.stringify(props.mandate)} {...props} />
}

function MandateForm({ catalog, market, mandate, busy, onSave, onRemove }: MandateEditorProps) {
  const [form, setForm] = useState<MandateFormState>(() => formFromMandate(mandate, catalog))
  const update = (patch: Partial<MandateFormState>) => setForm((prev) => ({ ...prev, ...patch }))
  const universeOptions = mandateUniverseOptions(catalog, market, form.universe || null)

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSave(form)
      }}
      className="space-y-4"
    >
      <fieldset disabled={busy} className="space-y-4">
      <fieldset className="space-y-3">
        <legend className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          Universe
        </legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <RadioField
            id="md-mode-preset"
            label="Catalog universe"
            checked={form.universeMode === 'preset'}
            onChecked={() => update({ universeMode: 'preset' })}
          />
          <RadioField
            id="md-mode-custom"
            label="Custom symbol list"
            checked={form.universeMode === 'custom'}
            onChecked={() => update({ universeMode: 'custom' })}
          />
        </div>
        {form.universeMode === 'preset' ? (
          <UniverseSelect
            id="md-universe"
            label="Mandate Universe"
            value={form.universe}
            onValue={(value) => update({ universe: value })}
            catalog={catalog}
            options={universeOptions}
            placeholder="Choose a universe"
          />
        ) : (
          <TextField
            id="md-symbols"
            label="Mandate Symbols"
            text={form.symbols}
            onText={(symbols) => update({ symbols })}
            placeholder={`Up to ${MAX_CUSTOM_SYMBOLS} tickers, e.g. AAPL, MSFT`}
          />
        )}
      </fieldset>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Strategy Sleeves
          </legend>
          {catalog.strategies.map((spec) => (
            <CheckboxField
              key={spec.id}
              id={`md-strategy-${spec.id}`}
              label={spec.name}
              checked={form.strategies.includes(spec.id)}
              onChecked={(checked) =>
                update({
                  strategies: checked
                    ? [...form.strategies, spec.id]
                    : form.strategies.filter((id) => id !== spec.id),
                })
              }
            />
          ))}
        </fieldset>
        <div className="space-y-4">
          <SelectField
            id="md-allocator"
            label="Mandate Allocator"
            value={form.allocationMethod}
            onValue={(value) =>
              update({ allocationMethod: value as MandateFormState['allocationMethod'] })
            }
          >
            {weightFreeAllocationMethods(catalog.allocation_methods).map((method) => (
              <option key={method} value={method}>
                {method}
              </option>
            ))}
          </SelectField>
          <SelectField
            id="md-freq"
            label="Rebalance Schedule"
            value={form.rebalanceFreq}
            onValue={(value) =>
              update({ rebalanceFreq: value as MandateFormState['rebalanceFreq'] })
            }
          >
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </SelectField>
          <SelectField
            id="md-period"
            label="History Window"
            value={form.period}
            onValue={(value) => update({ period: value as MandateFormState['period'] })}
          >
            <option value="6mo">6 Months</option>
            <option value="1y">1 Year</option>
            <option value="2y">2 Years</option>
            <option value="5y">5 Years</option>
          </SelectField>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <NumberField
          id="md-target-vol"
          label="Target Volatility"
          text={form.targetVol}
          onText={(targetVol) => update({ targetVol })}
        />
        <NumberField
          id="md-max-single"
          label="Max Single Weight"
          text={form.maxSingleWeight}
          onText={(maxSingleWeight) => update({ maxSingleWeight })}
        />
        <NumberField
          id="md-max-sector"
          label="Max Sector Weight"
          text={form.maxSectorWeight}
          onText={(maxSectorWeight) => update({ maxSectorWeight })}
        />
        <NumberField
          id="md-deadband"
          label="Turnover Deadband"
          text={form.turnoverDeadband}
          onText={(turnoverDeadband) => update({ turnoverDeadband })}
        />
        <NumberField
          id="md-selection-buffer"
          label="Selection Buffer (0.1 = 10%)"
          text={form.selectionBuffer}
          onText={(selectionBuffer) => update({ selectionBuffer })}
        />
        <NumberField
          id="md-soft-dd"
          label="Soft Drawdown"
          text={form.softDrawdown}
          onText={(softDrawdown) => update({ softDrawdown })}
        />
        <NumberField
          id="md-hard-dd"
          label="Hard Drawdown"
          text={form.hardDrawdown}
          onText={(hardDrawdown) => update({ hardDrawdown })}
        />
        <NumberField
          id="md-kill-dd"
          label="Kill Switch Drawdown"
          text={form.maxDrawdownKillSwitch}
          onText={(maxDrawdownKillSwitch) => update({ maxDrawdownKillSwitch })}
        />
      </div>
      <p className="text-xs text-muted-foreground">
        Limits are fractions: 0.25 is 25%. Leave soft and hard drawdown both empty to switch
        graded de-risking off. With Fit Target To Capital on, a rebalance keeps the names the
        equity can hold in whole lots and scales them up to carry the target&apos;s total weight,
        under the max single weight. A selection buffer keeps a held name in a cross-sectional
        sleeve while it ranks within the band; 0 is the plain top-k.
      </p>

      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <CheckboxField
          id="md-enabled"
          label="Mandate Enabled"
          checked={form.enabled}
          onChecked={(enabled) => update({ enabled })}
        />
        <CheckboxField
          id="md-regime"
          label="Regime Tilts"
          checked={form.regimeTilts}
          onChecked={(regimeTilts) => update({ regimeTilts })}
        />
        <CheckboxField
          id="md-fit"
          label="Fit Target To Capital"
          checked={form.fitTargetToCapital}
          onChecked={(fitTargetToCapital) => update({ fitTargetToCapital })}
        />
      </div>

      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={busy}>
          {busy ? (
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          ) : (
            <Save className="mr-2 h-4 w-4" />
          )}
          Save Mandate
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={busy || mandate === null} onClick={onRemove}>
          <Trash2 className="mr-2 h-4 w-4" />
          Remove Mandate
        </Button>
      </div>
      </fieldset>
    </form>
  )
}

function TextField({
  id,
  label,
  text,
  onText,
  placeholder,
}: {
  id: string
  label: string
  text: string
  onText: (value: string) => void
  placeholder?: string
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} value={text} placeholder={placeholder} onChange={(e) => onText(e.target.value)} />
    </div>
  )
}

function NumberField({
  id,
  label,
  text,
  onText,
}: {
  id: string
  label: string
  text: string
  onText: (value: string) => void
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        inputMode="decimal"
        value={text}
        onChange={(e) => onText(e.target.value)}
      />
    </div>
  )
}

function SelectField({
  id,
  label,
  value,
  onValue,
  children,
}: {
  id: string
  label: string
  value: string
  onValue: (value: string) => void
  children: ReactNode
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <select id={id} value={value} onChange={(e) => onValue(e.target.value)} className={SELECT_CLASS}>
        {children}
      </select>
    </div>
  )
}

function RadioField({
  id,
  label,
  checked,
  onChecked,
}: {
  id: string
  label: string
  checked: boolean
  onChecked: () => void
}) {
  return (
    <Label htmlFor={id} className="flex items-center gap-2 font-normal">
      <input
        id={id}
        type="radio"
        name="md-universe-mode"
        checked={checked}
        onChange={onChecked}
        className="h-4 w-4"
      />
      {label}
    </Label>
  )
}

function CheckboxField({
  id,
  label,
  checked,
  onChecked,
}: {
  id: string
  label: string
  checked: boolean
  onChecked: (checked: boolean) => void
}) {
  return (
    <Label htmlFor={id} className="flex items-center gap-2 font-normal">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(e) => onChecked(e.target.checked)}
        className="h-4 w-4"
      />
      {label}
    </Label>
  )
}
