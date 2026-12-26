'use client'

import { useState, type ReactNode } from 'react'
import { Loader2, Save, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { allocationMethodZh } from '@/lib/allocation-method-zh'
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
          股票池
        </legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <RadioField
            id="md-mode-preset"
            label="内置股票池"
            checked={form.universeMode === 'preset'}
            onChecked={() => update({ universeMode: 'preset' })}
          />
          <RadioField
            id="md-mode-custom"
            label="自定义代码"
            checked={form.universeMode === 'custom'}
            onChecked={() => update({ universeMode: 'custom' })}
          />
        </div>
        {form.universeMode === 'preset' ? (
          <UniverseSelect
            id="md-universe"
            label="委托的股票池"
            value={form.universe}
            onValue={(value) => update({ universe: value })}
            catalog={catalog}
            options={universeOptions}
            placeholder="选择股票池"
          />
        ) : (
          <TextField
            id="md-symbols"
            label="委托的代码"
            text={form.symbols}
            onText={(symbols) => update({ symbols })}
            placeholder={`最多 ${MAX_CUSTOM_SYMBOLS} 个代码，如 AAPL, MSFT`}
          />
        )}
      </fieldset>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            策略
          </legend>
          {catalog.strategies.map((spec) => (
            <CheckboxField
              key={spec.id}
              id={`md-strategy-${spec.id}`}
              label={spec.name_zh ?? spec.name}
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
            label="资金分配方式"
            value={form.allocationMethod}
            onValue={(value) =>
              update({ allocationMethod: value as MandateFormState['allocationMethod'] })
            }
          >
            {weightFreeAllocationMethods(catalog.allocation_methods).map((method) => (
              <option key={method} value={method}>
                {allocationMethodZh(method)}
              </option>
            ))}
          </SelectField>
          <SelectField
            id="md-freq"
            label="调仓频率"
            value={form.rebalanceFreq}
            onValue={(value) =>
              update({ rebalanceFreq: value as MandateFormState['rebalanceFreq'] })
            }
          >
            <option value="daily">每日</option>
            <option value="weekly">每周</option>
            <option value="monthly">每月</option>
          </SelectField>
          <SelectField
            id="md-period"
            label="历史窗口"
            value={form.period}
            onValue={(value) => update({ period: value as MandateFormState['period'] })}
          >
            <option value="6mo">近 6 个月</option>
            <option value="1y">近 1 年</option>
            <option value="2y">近 2 年</option>
            <option value="5y">近 5 年</option>
          </SelectField>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <NumberField
          id="md-target-vol"
          label="目标波动率(年化)"
          detail="填小数，0.12 即年化 12%。"
          text={form.targetVol}
          onText={(targetVol) => update({ targetVol })}
        />
        <NumberField
          id="md-max-single"
          label="单只上限"
          detail="填小数，0.25 即一只股票至多占资金的 25%。"
          text={form.maxSingleWeight}
          onText={(maxSingleWeight) => update({ maxSingleWeight })}
        />
        <NumberField
          id="md-max-sector"
          label="行业上限"
          detail="填小数，0.4 即一个行业至多占资金的 40%。"
          text={form.maxSectorWeight}
          onText={(maxSectorWeight) => update({ maxSectorWeight })}
        />
        <NumberField
          id="md-deadband"
          label="换手死区"
          detail="填小数，0.005 即 0.5%。"
          text={form.turnoverDeadband}
          onText={(turnoverDeadband) => update({ turnoverDeadband })}
        />
        <NumberField
          id="md-selection-buffer"
          label="选股缓冲"
          detail="填小数，0.1 即 10%。"
          text={form.selectionBuffer}
          onText={(selectionBuffer) => update({ selectionBuffer })}
        />
        <NumberField
          id="md-soft-dd"
          label="软回撤线"
          detail="填小数，0.1 即回撤 10%。"
          text={form.softDrawdown}
          onText={(softDrawdown) => update({ softDrawdown })}
        />
        <NumberField
          id="md-hard-dd"
          label="硬回撤线"
          detail="填小数，0.2 即回撤 20%。"
          text={form.hardDrawdown}
          onText={(hardDrawdown) => update({ hardDrawdown })}
        />
        <NumberField
          id="md-kill-dd"
          label="熔断回撤线"
          detail="填小数，0.2 即回撤 20%。"
          text={form.maxDrawdownKillSwitch}
          onText={(maxDrawdownKillSwitch) => update({ maxDrawdownKillSwitch })}
        />
      </div>
      <p className="text-xs text-muted-foreground">
        上限按比例填写：0.25 表示 25%。软回撤线和硬回撤线都留空则关闭分级降风险。开启「按资金适配目标」后，调仓只保留资金买得起整手的股票，并在单只上限内按比例放大它们，使仓位合计仍达到目标的总体重量。选股缓冲让横截面策略在股票排名落在这条带内时继续持有；0 表示只按前 k 名。
      </p>

      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <CheckboxField
          id="md-enabled"
          label="启用委托"
          checked={form.enabled}
          onChecked={(enabled) => update({ enabled })}
        />
        <CheckboxField
          id="md-regime"
          label="按市场状态做平滑倾斜"
          checked={form.regimeTilts}
          onChecked={(regimeTilts) => update({ regimeTilts })}
        />
        <CheckboxField
          id="md-fit"
          label="委托也按资金适配目标"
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
          保存委托
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={busy || mandate === null} onClick={onRemove}>
          <Trash2 className="mr-2 h-4 w-4" />
          删除委托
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
  detail,
  text,
  onText,
}: {
  id: string
  label: string
  detail?: string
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
      {detail && <p className="text-xs text-muted-foreground">{detail}</p>}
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
