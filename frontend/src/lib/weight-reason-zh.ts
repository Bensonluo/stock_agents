// 维度权重保持固定的原因：后端按维度给出英文原因串
// （`fundamental: no summary; technical: 4 runs < 12`），这里读成中文，
// 原因相同的维度并成一组。数字照原样，原文留在 title 上。

const DIMENSION_ZH: Record<string, string> = {
  technical: '技术面',
  fundamental: '基本面',
  sentiment: '情绪',
}
const DIMENSION_ORDER = Object.keys(DIMENSION_ZH)

const reasonZh = (reason: string): string => {
  const short = /^(\d+) runs < (\d+)$/.exec(reason)
  if (short) return `历史记录 ${short[1]} 次,不足 ${short[2]} 次`
  if (reason === 'no summary') return '还没有历史记录'
  if (reason === 'no dispersion estimate') return '历史记录太少'
  if (reason === 'no dimension shows positive measured IC') return '各维度的历史 IC 都不为正'
  return reason
}

const reasonLineZh = (reason: string): string => {
  // 不是逐维度的原因串：认得的整句读一遍,其余原样保留。
  if (!reason.includes(': ')) return reasonZh(reason)
  const entries = reason
    .split(';')
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part, at) => {
      const split = part.indexOf(': ')
      const key = part.slice(0, split)
      const known = split > 0 && key in DIMENSION_ZH
      return {
        name: known ? DIMENSION_ZH[key] : part,
        text: known ? reasonZh(part.slice(split + 2)) : '',
        rank: known ? DIMENSION_ORDER.indexOf(key) : DIMENSION_ORDER.length + at,
      }
    })
  const grouped: { text: string; names: string[] }[] = []
  for (const entry of [...entries].sort((a, b) => a.rank - b.rank)) {
    const found = grouped.find((group) => group.text === entry.text)
    if (found) found.names.push(entry.name)
    else grouped.push({ text: entry.text, names: [entry.name] })
  }
  return grouped.map((group) => group.names.join('、') + group.text).join(';')
}

export interface WeightProvenanceLike {
  mode: 'static' | 'adaptive'
  reason?: string | null
}

// 读不出（自适应权重、没有原因）时返回 null，由页面按原样显示。
export const weightReasonZh = (weights: WeightProvenanceLike | null | undefined): string | null => {
  if (!weights || weights.mode !== 'static' || !weights.reason) return null
  return `权重保持固定 —— ${reasonLineZh(weights.reason)}`
}
