/**
 * The label of the walk-forward card that shows the Sharpe a trial had to clear for the
 * Deflated Sharpe Ratio. The count of trials the hurdle was raised for is named beside it
 * when the result states one, so that the hurdle and the count are not read as the same
 * number.
 */
export function sr0HurdleLabel(nTrials: unknown): string {
  if (typeof nTrials !== 'number' || !Number.isInteger(nTrials) || nTrials <= 0) {
    return 'SR0 Hurdle'
  }
  return `SR0 Hurdle · ${nTrials} trial${nTrials === 1 ? '' : 's'}`
}