/** Chinese names for what a walk-forward archive does not retain. */
const NOT_RETAINED_ZH: Record<string, string> = {
  provider_raw_responses: '供应商原始数据',
  corporate_actions: '公司行动',
  adjustment_convention: '复权口径',
  historical_membership_provenance: '历史成分来源',
}

/** A key the page does not name is shown as stated. */
export const notRetainedZh = (keys: string[]): string =>
  keys.map((key) => NOT_RETAINED_ZH[key] ?? key).join('、')
