interface FitTargetCheckboxProps {
  id: string
  checked: boolean
  onChecked: (checked: boolean) => void
  /** A line under the switch that says what it does; the same line on every form that takes it. */
  hint?: string
}

// What the switch does, in the words every form that takes it uses.
export const FIT_TARGET_HINT =
  "With the fit on, a rebalance keeps the names the equity can hold in whole lots and scales them up to carry the target's total weight."

/**
 * The switch of the capital fit on a form that plans to one target: a backtest in the
 * multi-strategy panel, a walk-forward, and the manual rebalance of a paper account. The
 * words are shared, so every form asks for the same rule in the same way.
 */
export function FitTargetCheckbox({ id, checked, onChecked, hint }: FitTargetCheckboxProps) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
        <input
          id={id}
          type="checkbox"
          checked={checked}
          onChange={(event) => onChecked(event.target.checked)}
        />
        Fit target to capital
      </label>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}
