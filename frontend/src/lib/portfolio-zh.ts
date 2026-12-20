export const kindLabel = { watchlist: '自选', observation: '观察组合', paper: '模拟持仓' } as const
const reasons: Record<string, string> = {
  insufficient_cash: '现金不足，请调整权重或资金来源。',
  insufficient_holdings: '现有股票仓位不足，请调整权重。',
  cross_currency: '币种不同，请更换标的。',
  cross_market: '市场不同，请更换标的。',
  unknown_symbol: '无法确认标的，请检查代码或数据源。',
  weight_sum_above_one: '权重合计超过 100%，请调整。',
  weight_negative: '权重不能为负。',
  too_many_names: '观察组合最多 30 只股票。',
  personal_writes_disabled: '共享模式下个人写入已关闭。',
  fewer_than_60_common_days: '共同有效收益日不足 60 日，无法比较波动和相关性。',
  missing_prices: '部分行情缺失，无法比较波动和相关性。',
  price_provider_unavailable: '行情数据源未接通。',
  price_provider_error: '行情数据获取失败。',
  instrument_provider_error: '标的信息获取失败，请稍后重试。',
}
export const reasonZh = (code: string) => reasons[code] || code
export const percent = (value: string | number) => `${(Number(value) * 100).toFixed(2).replace(/\.00$/, '')}%`
