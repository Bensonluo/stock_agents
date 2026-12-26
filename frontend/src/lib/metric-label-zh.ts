// The Chinese a metric card and its section are read under, on every surface that
// deals cards into groups (the /quant backtest, the walk-forward panel, the paper
// account). A card's English label stays what the surface states and what the tests
// and the CSV column read: this module only names it for the page.

// A label is read in its parts: a prefix that says whose reading it is, and the name.
const PREFIXES: ReadonlyArray<[string, string]> = [
  ['OOS ', '样本外 '],
  ['Benchmark ', '基准 '],
]

const NAMES: ReadonlyMap<string, string> = new Map([
  ['Total Return', '累计收益'],
  ['Return', '收益'],
  ['CAGR', '年化收益'],
  ['Positive 3M Windows', '近 3 月窗口赚钱占比'],
  ['Positive 1Y Windows', '近 1 年窗口赚钱占比'],
  ['Best 3M Window', '最好 3 月窗口'],
  ['Worst 3M Window', '最差 3 月窗口'],
  ['Best 1Y Window', '最好 1 年窗口'],
  ['Worst 1Y Window', '最差 1 年窗口'],
  ['Sharpe', '夏普比率'],
  ['Sortino', '索提诺比率'],
  ['Martin', '马丁比率'],
  ['Min Track Record', '最短业绩记录'],
  ['Prob. Sharpe > 0', '夏普高于零的概率'],
  ['Stability', '曲线稳定性'],
  ['Tail Ratio 95/5', '尾部比率 95/5'],
  ['Max Drawdown', '最大回撤'],
  ['Longest Underwater', '最长水下时间'],
  ['Ulcer Index', '溃疡指数'],
  ['Recovery Factor', '修复系数'],
  ['Gain-to-Pain (Monthly)', '盈亏比(月度)'],
  ['Diversification', '分散度'],
  ['Alpha (Annual)', '年化 Alpha'],
  ['Beta', 'Beta'],
  ['R²', 'R²'],
  ['Autocorr Penalty', '自相关惩罚'],
  ['Batting Average', '跑赢基准占比'],
  ['Capture Ratio', '捕获比率'],
  ['Common Sense Ratio', '常识比率'],
  ['Correlation', '相关性'],
  ['CVaR 95% (Daily)', 'CVaR 95%(日度)'],
  ['VaR 95% (Daily)', 'VaR 95%(日度)'],
  ['Downside Capture', '下行捕获'],
  ['Upside Capture', '上行捕获'],
  ['Drawdown Reduction', '回撤缩减'],
  ['Information Ratio', '信息比率'],
  ['Kelly Fraction', '凯利比例'],
  ['Kurtosis (excess)', '超额峰度'],
  ['Skew', '偏度'],
  ['Omega', 'Omega 比率'],
  ['Sharpe 95% Band', '夏普 95% 区间'],
  ['Shuffled Max Drawdown', '打乱顺序后的最大回撤'],
  ['Shuffled Max Drawdown (95th)', '打乱顺序后的最大回撤(95 分位)'],
  ["Shuffled Paths Drawing This Run's", '打乱后回撤不小于本次的路径占比'],
  ['Smart Sharpe', '自相关调整后夏普'],
  ['Smart Sortino', '自相关调整后索提诺'],
  ['Tracking Error', '跟踪误差'],
  ['DSR Probability', '成绩高过运气的把握(DSR)'],
  ['IS → OOS Degradation', '样本内到样本外的衰减'],
  ['Initial Cash', '初始资金'],
  ['Total Net P&L', '净盈亏合计'],
  ['Realized Trading', '已实现'],
  ['Unrealized Open', '未实现'],
  ['Dividends & Corp Act', '分红与公司行为'],
  ['Daily CVaR 95%', 'CVaR 95%(日度)'],
  ['Daily VaR 95%', 'VaR 95%(日度)'],
  ['Benchmark Return', '基准收益'],
  ['Path Max Drawdown', '路径最大回撤(中位数)'],
  ['Path Max Drawdown (95th)', '路径最大回撤(95 分位)'],
  ["Paths Drawing This Run's", '回撤不小于本次的路径占比'],
  ['Path Ending Return (5th)', '路径期末收益(5 分位)'],
  ['Path Ending Return (95th)', '路径期末收益(95 分位)'],
  ['Excess', '超额收益'],
])

const SECTIONS: ReadonlyMap<string, string> = new Map([
  ['Winning Period', '各周期赚钱占比'],
  ['Best / Worst Period', '各周期最好与最差收益'],
  ['Distribution', '收益分布'],
  ['Sharpe Confidence', '夏普比率的把握'],
  ['Risk-Adjusted Readings', '风险调整读数'],
  ['Drawdown Reading', '回撤读数'],
  ['Rolling Window', '滚动窗口'],
  ['Returns', '收益'],
  ['Risk-Adjusted', '风险调整'],
  ['Drawdown', '回撤'],
  ['Book', '组合'],
  ['vs Benchmark', '相对基准'],
  ['Benchmark Fall & Windows', '基准回撤与窗口'],
  ['Out-of-Sample Returns', '样本外收益'],
  ['Out-of-Sample Performance', '样本外表现'],
  ['Out-of-Sample Drawdown', '样本外回撤'],
  ['Out-of-Sample Evidence', '样本外证据'],
])

/** A card's label in Chinese; a name this build does not list is shown as it was stated. */
export function metricLabelZh(label: string): string {
  // A listed whole name is read before its parts: `Benchmark Return` is one reading.
  const whole = NAMES.get(label)
  if (whole !== undefined) return whole
  for (const [from, to] of PREFIXES) {
    if (label.startsWith(from)) {
      // `OOS Benchmark …` carries both: each is named in its turn.
      const rest = metricLabelZh(label.slice(from.length))
      return rest === label.slice(from.length) ? label : `${to}${rest}`
    }
  }
  return NAMES.get(label) ?? label
}

// The ways a card's value is put together in English; each is restated in Chinese.
type Restated = string | ((match: string, ...groups: string[]) => string)

const VALUES: ReadonlyArray<[RegExp, Restated]> = [
  [/^(\d+) bars \((\d+) open at the end\)$/, '$1 根(期末仍有 $2 根未修复)'],
  [/^(\d+) needed, (\d+) run$/, '需要 $1 根,已跑 $2 根'],
  // `61.1% of 180` and `269 of 504 bars`.
  [/^([\d.]+%?) of (\d+)( bars)?$/, (_match, share, windows, bars = '') => `${share} / ${windows}${bars === '' ? '' : ' 根'}`],
  [/^(\d+) bars$/, '$1 根'],
]

/** A card's value in Chinese where it carries a count in English; a number or a ratio is shown as stated. */
export function metricValueZh(value: string): string {
  for (const [pattern, restated] of VALUES) {
    if (pattern.test(value)) return value.replace(pattern, restated as string)
  }
  return value
}

/** A section's title in Chinese, `OOS ` and `Benchmark ` included; an unlisted one is shown as stated. */
export function metricSectionZh(title: string): string {
  const oos = title.startsWith('OOS ') ? '样本外' : ''
  const bare = oos === '' ? title : title.slice(4)
  const listed = SECTIONS.get(bare)
  if (listed !== undefined) return `${oos}${listed}`
  // The single-symbol page names a benchmark section after its symbol: `vs ^GSPC`.
  const against = /^(.+) Fall$/.exec(bare)
  if (against !== null) return `${oos}${against[1]} 的回撤`
  return /^vs (.+)$/.test(bare) ? `${oos}相对 ${bare.slice(3)}` : title
}
