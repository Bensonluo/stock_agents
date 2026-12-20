import type { QuantDataMeta, WalkForwardInputSnapshot as Snapshot } from '@/lib/quant-api'
import { notRetainedZh } from '@/lib/reproducibility-zh'

/** The inputs actually loaded, without implying that the data or code were archived. */
export function WalkForwardInputSnapshot({
  snapshot,
  dataMeta,
}: {
  snapshot?: Snapshot
  dataMeta?: QuantDataMeta | null
}) {
  if (!snapshot) return null
  // Provider exception messages may contain endpoints or credentials. Export
  // the explicit data-coverage fields, not untrusted raw failure strings.
  const dataCoverage = dataMeta ? {
    universe: dataMeta.universe ?? null,
    market: dataMeta.market ?? null,
    period: dataMeta.period ?? null,
    bars: dataMeta.bars ?? null,
    start: dataMeta.start ?? null,
    end: dataMeta.end ?? null,
    loaded_symbols: dataMeta.loaded_symbols ?? null,
    failed_symbols: dataMeta.failed_symbols ?? null,
    benchmark: dataMeta.benchmark ?? null,
    membership: dataMeta.membership ? {
      universe: dataMeta.membership.universe ?? null,
      index_code: dataMeta.membership.index_code ?? null,
      source: dataMeta.membership.source ?? null,
      as_of: dataMeta.membership.as_of ?? null,
      point_in_time: dataMeta.membership.point_in_time ?? null,
      members: dataMeta.membership.members ?? null,
      fetched_at: dataMeta.membership.fetched_at ?? null,
      cache_age_hours: dataMeta.membership.cache_age_hours ?? null,
      members_stale: dataMeta.membership.members_stale ?? null,
      sector_source: dataMeta.membership.sector_source ?? null,
      sector_fetched_at: dataMeta.membership.sector_fetched_at ?? null,
      sector_coverage: dataMeta.membership.sector_coverage ?? null,
      sector_count: dataMeta.membership.sector_count ?? null,
      sector_collisions: dataMeta.membership.sector_collisions ?? null,
      sectors_stale: dataMeta.membership.sectors_stale ?? null,
      caveat: dataMeta.membership.caveat ?? null,
    } : null,
    fundamentals: dataMeta.fundamentals ? {
      enabled: dataMeta.fundamentals.enabled ?? null,
      pit_lag_days: dataMeta.fundamentals.pit_lag_days ?? null,
      loaded_symbols: dataMeta.fundamentals.loaded_symbols ?? null,
      failed_symbols: dataMeta.fundamentals.failed_symbols ?? null,
      market_caps_symbols: dataMeta.fundamentals.market_caps_symbols ?? null,
      fields: dataMeta.fundamentals.fields ?? null,
      restated_records_count: dataMeta.fundamentals.restated_records_count ?? null,
      restatement_caveat: dataMeta.fundamentals.restatement_caveat ?? null,
    } : null,
    unpriced_tail_bars: dataMeta.unpriced_tail_bars ?? null,
    provider_backoff: dataMeta.provider_backoff
      ? Object.fromEntries(Object.entries(dataMeta.provider_backoff).map(([name, row]) => [name, {
        state: row.state ?? null,
        paused_until: row.paused_until ?? null,
        cooldown_seconds: row.cooldown_seconds ?? null,
        consecutive_failures: row.consecutive_failures ?? null,
        escalations: row.escalations ?? null,
        skipped: row.skipped ?? null,
      }]))
      : null,
  } : null
  const exported = {
    ...snapshot,
    data_coverage: dataCoverage,
    data_coverage_note: dataMeta
      ? '未报告的字段为 null，不能视为完整。逐标的行情供应商未在此记录中提供。'
      : '本次结果未提供数据覆盖和来源信息。',
    fingerprint_scope: '完整已加载面板的内容标识，不代表本策略使用的因子等价。',
  }
  const json = JSON.stringify(exported, null, 2)
  const coverage = snapshot.close_coverage
  const fieldCoverage = snapshot.field_coverage
  const withGaps = coverage?.rows.filter(
    (row) => row.missing_or_nonfinite_closes + row.nonpositive_closes > 0
  ) ?? []
  return (
    <details className="rounded-md border border-border px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium">本次检验的输入记录</summary>
      <div className="mt-2 space-y-2 text-muted-foreground">
        <p>{snapshot.start} 至 {snapshot.end} · {snapshot.bars} 根行情 · {snapshot.symbols.length} 只标的</p>
        <p>面板指纹版本：{snapshot.panel_fingerprint_version}</p>
        <p className="break-all">数据指纹：{snapshot.panel_fingerprint}</p>
        <p>指纹标识完整已加载面板，即使当前策略未使用的面板字段改变，指纹也可能不同，不能据此判断策略因子是否等价。</p>
        {snapshot.reproducibility ? (
          <>
            <p>{snapshot.reproducibility.status === 'rerunnable_from_archive' ? '可按归档重跑（受限）' : '仅指纹，无法完整复现'}</p>
            <p>未保留：{notRetainedZh(snapshot.reproducibility.not_retained)}</p>
            <p>代码版本 {snapshot.reproducibility.code.version ?? `未知（${snapshot.reproducibility.code.reason ?? '未知原因'}）`}{snapshot.reproducibility.code.dirty ? '（含未提交修改）' : ''}</p>
            <p className="break-all">依赖锁定文件哈希：{snapshot.reproducibility.dependencies.lock_sha256 ?? '未知'}</p>
          </>
        ) : <p>该记录没有保存行情原始数据和运行代码版本，无法保证重新运行得到相同结果。</p>}
        {snapshot.candidate_configurations_incomplete && snapshot.candidate_configurations_incomplete.length > 0 && (
          <p>部分候选的配置未能记录：{snapshot.candidate_configurations_incomplete.join('、')}。</p>
        )}
        {!dataMeta && <p>本次结果未提供数据覆盖和来源信息。</p>}
        {coverage && (
          <div aria-label="收盘价覆盖情况" role="note" className="space-y-1">
            <p>收盘价覆盖 · 面板共 {coverage.panel_dates} 个日期 · 已加载 {coverage.symbols_total} 只标的，记录 {coverage.symbols_returned} 只{coverage.symbols_omitted > 0 ? `，另有 ${coverage.symbols_omitted} 只未记录` : ''}。</p>
            <p>面板日期是已加载行情日期的并集，并非交易所交易日历。无效收盘价无法证明停牌或上市、退市日期。加载失败的标的另见数据披露。</p>
            {withGaps.length > 0 ? (
              <>
                <p>已记录标的中，有 {withGaps.length} 只有缺失或非正数收盘价。按缺失数量列出最多 10 只。</p>
                <ul className="space-y-1">
                  {withGaps.slice(0, 10).map((row) => (
                    <li key={row.symbol}>
                      {row.symbol} · 有效 {row.valid_closes}/{row.panel_dates} · 缺失或非有限 {row.missing_or_nonfinite_closes} · 非正数 {row.nonpositive_closes}
                      {' '}· 首末有效日期 {row.first_valid_close_date ?? '暂无'} 至 {row.last_valid_close_date ?? '暂无'}
                    </li>
                  ))}
                </ul>
                {withGaps.length > 10 && <p>另有 {withGaps.length - 10} 只未在此展开，可查看输入记录。</p>}
              </>
            ) : coverage.rows.length > 0
              ? <p>已记录标的在面板日期上均有有限正数收盘价。</p>
              : <p>本次没有可展示的逐标的收盘价记录。</p>}
          </div>
        )}
        {!coverage && <p>本次结果未提供逐标的收盘价覆盖信息。</p>}
        {fieldCoverage && (
          <div aria-label="逐字段行情覆盖" role="note">
            <p>逐字段覆盖：{fieldCoverage.invalid_cells} 个无效数据格；输入记录中列出 {fieldCoverage.events_returned} 个日期、标的及字段明细{fieldCoverage.events_omitted > 0 ? `，另有 ${fieldCoverage.events_omitted} 个未列出` : ''}。</p>
            <p>仅覆盖已加载标的及面板日期，有限数值不代表历史披露时间准确。未提供的字段单独列出。</p>
            <p>未提供：{fieldCoverage.fields.filter((field) => field.status === 'not_provided').map((field) => field.field).join('、') || '无'}</p>
          </div>
        )}
        <details>
          <summary className="cursor-pointer">查看标的、配置与可用的数据披露</summary>
          <pre className="mt-2 max-h-80 overflow-auto rounded bg-muted p-2 text-xs">{json}</pre>
        </details>
        <a
          className="inline-block text-blue-700 underline"
          href={`data:application/json;charset=utf-8,${encodeURIComponent(json)}`}
          download="walk-forward-input-snapshot.json"
        >
          下载输入记录
        </a>
      </div>
    </details>
  )
}
