export interface AnalysisResult {
  thread_id: string
  query: string
  symbols: string[]
  decision?: {
    decisions?: Record<string, {
      symbol: string
      action: string
      decision_status?: 'assessed' | 'insufficient_data' | 'risk_limited'
      confidence: number
      score: number | null
      rationale?: string
      component_scores?: {
        technical?: number
        fundamental?: number
        sentiment?: number
      }
      price_targets?: {
        current: number
        stop_loss?: number
        target?: number
      }
      position_size?: {
        percentage_of_portfolio?: number
        sizing_rationale?: string
      }
    }>
    portfolio_summary?: {
      total_symbols: number
      buy_recommendations: number
      sell_recommendations: number
      hold_recommendations: number
      avg_confidence: number | null
    }
    // IC 反馈边的 provenance：本次 run 的复合分混合来自静态 45/30/15
    // 还是测得的维度 IC（决策层每次 run 顶层发射，一块对整次 run）。
    dimension_weights?: {
      mode: 'static' | 'adaptive'
      reason?: string | null
      static_weights: Record<string, number>
      weights: Record<string, number>
      lambda?: number | null
      runs_weakest_dimension?: number | null
      runs_evaluated?: number | null
      horizon_bars?: number | null
      per_dimension?: Record<string, {
        qualified: boolean
        reason?: string
        runs?: number
        ic_mean?: number
        ic_positive_rate?: number
      }>
    }
  }
  report?: {
    sections?: Record<string, any>
  }
  technical_analysis?: any
  fundamental_analysis?: any
  sentiment_analysis?: any
  risk_assessment?: any
  agent_status: Record<string, string>
  execution_metadata?: {
    execution_time?: number
    had_errors?: boolean
    agent_timings?: Record<string, number>
  }
}

// 期权隐含情绪标注 —— wire 上的 report.sections.risk_analysis.option_implied
// （ReAct 视图）或顶层 risk_assessment.option_implied（pipeline 视图）。
// 镜像 app/tools/data/option_signals.py::build_option_implied：仅当后端产出
// 时存在，降级 run 整键缺席（pipeline 形状键在值可为 null）。纯标注，不参与评分。
export interface OptionImpliedQvix {
  current: number
  as_of: string | null
  percentile_1y: number | null // 0-1 排名
  history_days: number
}

export interface OptionImpliedIv {
  status: string
  atm_iv_near: number | null // 比率：0.18 = 18%
  near_expiry: string | null
  atm_iv_next: number | null
  next_expiry: string | null
  term_structure: number | null // 近月 − 次月；负值 = 期限倒挂（近端恐慌）
  skew_25d: number | null // 认沽翼 − 认购翼（比率）
  n_contracts: number
  n_filtered: number
}

export interface OptionImpliedPcr {
  market_pcr: number | null
  by_underlying: Record<string, unknown>
}

export interface OptionImplied {
  status: 'ok' | 'insufficient_data'
  regime: string | null // '恐慌' | '自满' | '中性'，缺 QVIX 分位时为 null
  qvix: OptionImpliedQvix | null
  iv: OptionImpliedIv | null
  pcr: OptionImpliedPcr | null
  generated_at: string
}

// CN 分析师一致预期标注 —— wire 上的 report.sections.fundamental_analysis.
// by_symbol[symbol].consensus（ReAct 与 pipeline 双视图同源）。镜像
// app/tools/data/consensus.py 的发射契约：仅 CN symbol 且至少一条腿
// （THS EPS 预测 / 新浪评级）有产出时存在，降级 run 整键缺席
// （optional-key 约定）。纯标注，不参与评分。
export interface ConsensusEpsForecast {
  year1: number
  eps_mean: number
  org_count: number | null // 覆盖机构数：键恒在、无覆盖为 null
  industry_avg: number | null // 同业均值：同上
  year2?: number // 严格 year1+1 才发射
  eps_mean_year2?: number
  implied_growth?: number // mean2/mean1 − 1，仅 eps_mean > 0 时发射
}

export interface ConsensusTargetPrice {
  count: number // ≥ MIN_TARGET_OBSERVATIONS(3) 才有本块
  mean: number
  median: number
  // = CONSENSUS_RATING_WINDOW_DAYS (180)；yfinance 快照没有评级窗口语义,不带这一项
  window_days?: number
  implied_upside?: number // mean/price − 1，仅现价 > 0 时发射
}

export interface ConsensusRatings {
  counts: Record<string, number> // 五档全键：买入/增持/中性/减持/卖出
  dominant: string // 平票偏多头档（max 保首）
  total: number
}

export interface Consensus {
  status: 'ok' | 'insufficient_data' // ok = eps_forecast 或 target_price 在场；仅评级 → insufficient_data
  eps_forecast?: ConsensusEpsForecast
  target_price?: ConsensusTargetPrice
  ratings?: ConsensusRatings
}

// 基本面趋势标注 —— wire 上的 report.sections.fundamental_analysis.
// by_symbol[symbol].trend（ReAct 与 pipeline 双视图同源）。镜像
// app/analysis/fundamental/trends.py 的发射契约：CN（indicators_history）
// 发 basis=same_period_prior_year 的同比块，US/HK（statements_quarterly）
// 发 basis=quarter_over_quarter 的环比块；无诚实锚点时整键缺席
// （optional-key 约定）。纯标注，不参与评分。
export interface TrendYoYMetric {
  value: number // 比率单位（0.31 = 31%）
  year_ago: number
  delta: number // value − year_ago，百分点差按比率解释
  direction: 'improving' | 'deteriorating' | 'flat'
}

export interface TrendQuarterPoint {
  quarter: string // ISO 日期
  value: number // 报表原币种绝对值
}

export interface TrendQoQMetric {
  quarters: TrendQuarterPoint[] // 旧 → 新，NaN 季已从该行剔除
  latest_qoq_delta: number // 末两点差（绝对值）
  direction: 'improving' | 'deteriorating' | 'flat'
}

export interface Trend {
  basis: 'same_period_prior_year' | 'quarter_over_quarter'
  as_of?: string // CN 专用：锚定行日期
  metrics: Record<string, TrendYoYMetric | TrendQoQMetric>
}

// 催化剂时间轴标注 —— wire 上的 report.sections.catalysts.by_symbol[symbol]
// （ReAct 与 pipeline 双视图同源）。镜像后端发射契约：仅当标的至少有一条
// 未来事件或一条近四季 EPS 预期差时发射 per-symbol 条目，降级 run 整键缺席
// （optional-key 约定）。纯标注，不参与评分。事件按日期升序、仅含未来事件；
// detail 为可选的数字字典（分红 {amount, yield_pct} / 解禁 {shares,
// pct_of_float} / 业绩 {eps_hint}）。*_pct 字段按百分点解释（25 = +25%）。
export type CatalystBucket = '1w' | '1m' | '3m' | 'later'
export type CatalystEventType =
  | 'earnings' | 'dividend' | 'split' | 'preannouncement' | 'unlock' | 'other'

export interface CatalystEvent {
  date: string // YYYY-MM-DD
  days_until: number // 距今天数（0 = 今天）
  bucket: CatalystBucket
  type: CatalystEventType
  title: string
  detail?: Record<string, number>
}

export interface EarningsSurprise {
  date: string // YYYY-MM-DD
  estimate: number
  actual: number
  surprise_pct: number // 百分点（wire _pct 约定：25 = +25%）
}

export interface SymbolCatalysts {
  events?: CatalystEvent[] // 日期升序、仅未来事件
  earnings_surprise?: EarningsSurprise[] // 近四季，可能为空
  // 迭代 255 的标注层计算叶:quarters 自名分母(只数带数值偏差的季度),
  // beats 只数正向,mean 带符号。缺省 = 后端无数值行,不渲染。
  surprise_summary?: {
    quarters: number
    beats: number
    mean_surprise_pct: number
  }
}
