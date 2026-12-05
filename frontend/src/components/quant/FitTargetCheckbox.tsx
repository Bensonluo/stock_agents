interface FitTargetCheckboxProps {
  id: string
  checked: boolean
  onChecked: (checked: boolean) => void
}

/**
 * The switch of the capital fit on a form that plans to one target: a backtest in the
 * multi-strategy panel, and the manual rebalance of a paper account. The words are
 * shared, so both forms ask for the same rule in the same way.
 */
export function FitTargetCheckbox({ id, checked, onChecked }: FitTargetCheckboxProps) {
  return (
    <label htmlFor={id} className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(event) => onChecked(event.target.checked)}
      />
      Fit target to capital
    </label>
  )
}
