// The Chinese an allocation method is named by in a form's options. The option's
// value stays the key the backend reads; this module only names it for the page.

const NAMES: ReadonlyMap<string, string> = new Map([
  ['equal', '等权'],
  ['inv_vol', '反波动率加权'],
  ['risk_parity', '风险平价'],
  ['hrp', '分层风险平价'],
  ['static', '固定策略权重'],
])

/** An allocation method in Chinese; a key this build does not list is shown as it was stated. */
export function allocationMethodZh(method: string): string {
  return NAMES.get(method) ?? method
}
