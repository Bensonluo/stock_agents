'use client'

import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { API, type StrictDirectionReplayResponse } from '@/lib/utils'

const REASONS: Record<string, string> = {
  feature_disabled: '严格回放尚未启用。',
  price_or_calendar_unverified: '行情复权口径或交易日历尚无法确认，暂不能计算。',
  pending_maturity: '符合条件的判断尚未到达观察期。',
  no_eligible_claims: '暂无可评估的方向性判断。',
  request_timed_out: '行情检查超时，请稍后重试。',
  source_unavailable: '行情来源暂不可用，请稍后重试。',
  source_use_not_confirmed: '来源使用未确认。',
  invalid_snapshot: '行情快照不可用或无法核验。',
  provider_version_missing: '行情来源版本缺失。',
  instrument_unverified: '标的或交易所信息未确认。',
  calendar_mismatch: '行情日期与交易日历不一致。',
  split_inconsistent: '拆股与收盘价未能核对一致。',
  invalid_values: '行情数值无效。',
}

export function StrictDirectionReplay({ horizon }: { horizon: number }) {
  const [data, setData] = useState<StrictDirectionReplayResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(false)
  const generation = useRef(0)

  useEffect(() => {
    setData(null)
    setError(false)
    setLoading(false)
    return () => { generation.current += 1 }
  }, [horizon])

  const check = async () => {
    setLoading(true)
    setError(false)
    const request = generation.current
    try {
      const result = await API.getStrictDirectionReplay(horizon)
      if (generation.current === request) setData(result)
    } catch {
      if (generation.current === request) {
        setData(null)
        setError(true)
      }
    } finally {
      if (generation.current === request) setLoading(false)
    }
  }

  return (
    <section aria-label="严格时间回放" className="space-y-2 border-t pt-3">
      <h3 className="text-sm font-semibold">严格时间回放</h3>
      <p className="text-xs text-muted-foreground">
        按报告生成后的首个可用收盘时点检查方向，与上方旧版统计分开。
        需要可验证的交易日历和复权行情，检查时可能需要加载行情。
      </p>
      <Button type="button" variant="outline" size="sm" disabled={loading} onClick={check}>
        {loading ? '检查中…' : '检查严格回放'}
      </Button>
      {error && <p role="alert" className="text-xs text-muted-foreground">严格回放检查失败，请稍后重试。</p>}
      {data && (
        <div role="status" className="space-y-1 text-xs text-muted-foreground">
          {data.status !== 'ok' ? (
            <p>{REASONS[data.reason ?? ''] ?? '严格回放暂不可用。'}</p>
          ) : (
            <p>已评估 {data.counts.evaluated ?? 0} 个判断，观察期 {data.horizon_bars} 个交易日。</p>
          )}
          {(data.source_rejections ?? []).map((item) => (
            <p key={item.symbol}>{item.symbol} · {REASONS[item.reason] ?? '行情来源暂不可用。'}</p>
          ))}
          {(data.source_rejections_omitted ?? 0) > 0 && (
            <p>另有 {data.source_rejections_omitted} 个标的未列出。</p>
          )}
          {data.records_examined != null && <p>检查 {data.records_examined} 条记录。</p>}
          {data.rank_ic?.reason === 'fewer_than_3_symbols' && (
            <p>同一截面不足 3 只有效标的，不计算秩 IC。</p>
          )}
          {(data.counts.claims_unknown_action ?? 0) > 0 && (
            <p>无法识别的动作，已排除 · {data.counts.claims_unknown_action} 个判断</p>
          )}
          {(data.counts.claims_missing_or_invalid_strength ?? 0) > 0 && (
            <p>缺少有效强度（不影响方向评估） · {data.counts.claims_missing_or_invalid_strength} 个判断</p>
          )}
          {(data.counts.excluded_missing_price_convention ?? 0) > 0 && (
            <p>行情复权口径未确认 · {data.counts.excluded_missing_price_convention} 个判断</p>
          )}
          {(data.counts.excluded_missing_calendar ?? 0) > 0 && (
            <p>交易日历未确认 · {data.counts.excluded_missing_calendar} 个判断</p>
          )}
          {(data.counts.excluded_source_unavailable ?? 0) > 0 && (
            <p>行情来源不可用 · {data.counts.excluded_source_unavailable} 个判断</p>
          )}
          {(data.counts.records_legacy_without_timestamp ?? 0) > 0 && (
            <p>旧记录缺少可靠的判断时间 · {data.counts.records_legacy_without_timestamp} 条记录</p>
          )}
          {(data.counts.pending_maturity ?? 0) > 0 && (
            <p>观察期尚未结束 · {data.counts.pending_maturity} 个判断</p>
          )}
          {(data.symbols_omitted_by_limit ?? 0) > 0 && (
            <p>本次检查数量已达上限，未检查 {data.symbols_omitted_by_limit} 个标的。</p>
          )}
          {data.observations.length > 0 && (
            <ul className="space-y-1">
              {data.observations.slice(0, 20).map((item, i) => (
                <li key={`${item.symbol}-${item.entry_date}-${i}`}>
                  {item.symbol} · {item.entry_date} 至 {item.exit_date} ·
                  价格方向与当时判断{item.correct ? '一致' : '不一致'} ·
                  来源：{item.source ?? '未记录'} · 公式版本：{item.formula_version ?? '未记录'}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
