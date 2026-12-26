// A strategy parameter is named on the wire as the engine knows it (`sma_short`). The page
// names it as the form's own field does, so a result reads in the words the reader filled in.
// A name this build does not list is shown as it was stated.
const PARAM_NAMES_ZH: ReadonlyMap<string, string> = new Map([
  ['sma_short', '短周期'],
  ['sma_long', '长周期'],
  ['rsi_period', 'RSI 周期'],
  ['rsi_overbought', '超买阈值'],
  ['rsi_oversold', '超卖阈值'],
  ['fast_period', '快线 EMA'],
  ['slow_period', '慢线 EMA'],
  ['signal_period', '信号线 EMA'],
  ['score_threshold', '信号分数阈值'],
])

export function paramNameZh(name: string): string {
  return PARAM_NAMES_ZH.get(name) ?? name
}

/** A parameter set on one line: `短周期 20 · 长周期 50`. */
export function formatParamsZh(params: Record<string, number>): string {
  return Object.entries(params)
    .map(([name, value]) => `${paramNameZh(name)} ${value}`)
    .join(' · ')
}
