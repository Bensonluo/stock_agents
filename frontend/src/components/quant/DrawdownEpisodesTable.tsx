import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { readDrawdownEpisodes, sleeveBlendGap } from '@/lib/drawdown-episodes'
import { keyAsName, type SleeveNamer } from '@/lib/sleeve-names'

import { fmtPct } from './format'
import { ScrollRegion } from '@/components/ui/scroll-region'

const HEAD = 'px-2 py-1 text-right font-medium text-muted-foreground'
const CELL = 'px-2 py-1 text-right font-mono'

/** The deepest stretches a run spent under water, with when and how long each took. */
export function DrawdownEpisodesTable({
  episodes,
  nameOf = keyAsName,
}: {
  episodes: unknown
  /** Reads a sleeve key as its name; a surface without a catalog states the key. */
  nameOf?: SleeveNamer
}) {
  const rows = readDrawdownEpisodes(episodes)
  if (!rows) return null
  const sleeves = rows.some((e) => e.sleeve_contributions)
  const gap = sleeves ? sleeveBlendGap(rows) : null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">最深回撤</CardTitle>
        <CardDescription>
          资金曲线跌破前高后到重新回到前高之间的每一段，按深度从深到浅排列；列出深度、从前高到谷底的 bar
          数、回到前高用了多少 bar。运行结束时仍在水下的一段记为尚未修复。多策略运行还会列出各策略对每段下跌的贡献:
          按前一根 bar 的持仓权重乘以该策略的收益，在整段下跌上累加。
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ScrollRegion className="overflow-x-auto">
          <table aria-label="最深回撤" className="w-full text-xs">
            <thead>
              <tr>
                <th scope="col" className={HEAD}>前高日</th>
                <th scope="col" className={HEAD}>谷底日</th>
                <th scope="col" className={HEAD}>修复日</th>
                <th scope="col" className={HEAD}>深度</th>
                <th scope="col" className={HEAD}>到谷底的 bar 数</th>
                <th scope="col" className={HEAD}>修复用的 bar 数</th>
                {sleeves && <th scope="col" className={HEAD}>各策略在下跌中的贡献</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((episode) => (
                <tr key={`${episode.peak_date}-${episode.trough_date}`}>
                  <td className={CELL}>{episode.peak_date}</td>
                  <td className={CELL}>{episode.trough_date}</td>
                  <td className={CELL}>{episode.recovery_date ?? '尚未修复'}</td>
                  <td className={`${CELL} text-red-600`}>{fmtPct(episode.depth, 2)}</td>
                  <td className={CELL}>{episode.bars_to_trough}</td>
                  <td className={CELL}>{episode.bars_to_recover ?? '尚未修复'}</td>
                  {sleeves && (
                    <td className={`${CELL} whitespace-nowrap`}>
                      {episode.sleeve_contributions
                        ?.map(
                          ([name, value]) =>
                            `${nameOf(name)} ${value < 0 ? '-' : '+'}${fmtPct(Math.abs(value), 2)}`,
                        )
                        .join(' · ') ?? '—'}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
        {gap && (
          <p className="mt-2 text-xs text-muted-foreground">
            这一段下跌里资金曲线跌了 {fmtPct(gap.depth, 2)}，各策略加起来是 {fmtPct(gap.blend, 2)}
            :策略读数按运行实际持有的账本逐 bar 计算、未扣费用，差距这么大来自费用，或下跌中途账本变过。
          </p>
        )}
      </CardContent>
    </Card>
  )
}
