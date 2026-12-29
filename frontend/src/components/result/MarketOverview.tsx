'use client'

import { type Reading, missingFromPartial, quoteCurrency, quotePrice } from './report-reading'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { formatNumber } from '@/lib/format'

// 市场概览组件
export function MarketOverview({ data, reading }: { data: any; reading?: Reading }) {
  if (!data || typeof data !== 'object') return <p className="text-slate-500">暂无数据</p>

  const symbols = data.symbols_analyzed || []
  const date = data.analysis_date

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4 text-sm">
        <span className="text-slate-500">分析日期：</span>
        <span className="font-medium">{date || '-'}</span>
      </div>

      {data.market_summary && (
        <div className="space-y-3">
          {Object.entries(data.market_summary).filter(([s]) => !missingFromPartial(reading, s)).map(([symbol, info]: [string, any]) => (
            <div key={symbol} className="p-3 bg-slate-50 rounded-lg">
              <div className="flex items-center justify-between mb-2">
                <span className="font-medium">{info.company_name || symbol}</span>
                <Badge variant="outline">{symbol}</Badge>
              </div>
              <div className="grid grid-cols-2 gap-4 text-sm">
                <div>
                  <span className="text-slate-500">当前价格</span>
                  <p className="font-semibold">{typeof info.current_price === 'number' && Number.isFinite(info.current_price) ? quotePrice(reading?.by_symbol[symbol] ? reading.by_symbol[symbol].price : info.current_price, quoteCurrency(symbol, info.currency, reading?.by_symbol[symbol])) : '暂无'}</p>
                </div>
                <div>
                  <span className="text-slate-500">涨跌幅</span>
                  <p className={cn(
                    "font-semibold",
                    (info.change_percent || 0) >= 0 ? "text-green-700" : "text-red-600"
                  )}>
                    {typeof info.change_percent === 'number' && Number.isFinite(info.change_percent)
                      ? `${info.change_percent >= 0 ? '+' : ''}${formatNumber(info.change_percent, 2)}%`
                      : '暂无'}
                  </p>
                </div>
                {/* 迭代 253 的标注层计算叶：后端从同块兄弟键推导，前端只读现成值。
                    week_52_position 不钳位(>1 = 过期带下创新高，是信息);
                    量比命名自己的分母(今量/均量)。任一叶缺省 → 整格不渲染。 */}
                {info.week_52_position != null && (
                  <div>
                    <span className="text-slate-500">52周区间</span>
                    <p className="font-semibold">
                      {info['52_week_low'] != null && info['52_week_high'] != null
                        ? `${formatNumber(info['52_week_low'], 2)}–${formatNumber(info['52_week_high'], 2)} · `
                        : ''}
                      {(info.week_52_position * 100).toFixed(1)}%
                    </p>
                  </div>
                )}
                {info.volume_ratio != null && (
                  <div>
                    <span className="text-slate-500">今量/均量</span>
                    <p className="font-semibold">{info.volume_ratio.toFixed(2)}×</p>
                  </div>
                )}
                {info.earnings?.next_earnings_date != null && (
                  <div className="col-span-2 flex justify-between">
                    <span className="text-slate-500">
                      {/* CN 法定披露窗带 title(如「年报/一季报披露截止」)——
                          截止日不是预约财报日，标题即标签；US 形状(无 title)
                          保持原「下次财报」标签。 */}
                      {info.earnings.title || '下次财报'}
                    </span>
                    <span className={cn(
                      "font-medium",
                      info.earnings.days_until <= 7 ? "text-amber-700" : "text-slate-600"
                    )}>
                      {info.earnings.next_earnings_date}
                      <span className="ml-1 font-normal text-slate-500">
                        （{info.earnings.days_until === 0 ? '今天' : `${info.earnings.days_until} 天后`}）
                      </span>
                    </span>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
