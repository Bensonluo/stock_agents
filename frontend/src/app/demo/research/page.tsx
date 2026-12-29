'use client'

import { Suspense, useState } from 'react'
import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { CaseFrame, CaseFigures } from '@/components/demo/CaseFrame'

const responses = ['维持标准', '继续查证', '结束跟踪']
const outcomes = ['三季报已披露', '只有股价变化', '缺营业成本']
const revenue = 3000 - 2000
const cost = 2077 - 1361
const margin = Math.round(((revenue - cost) / revenue) * 1000) // tenths of a percent
const prior = Math.round(((1000 - (1361 - 682)) / 1000) * 1000)
const points = (n: number) => (n / 10).toFixed(1) + ' 个百分点'

function ResearchCase() {
  const [target, setTarget] = useState(300)
  const [revealed, setRevealed] = useState(false)
  const [scenario, setScenario] = useState(0)
  const [decision, setDecision] = useState('')
  const [answer, setAnswer] = useState('')
  const reset = () => {
    setTarget(300)
    setRevealed(false)
    setScenario(0)
    setDecision('')
    setAnswer('')
  }
  const gap = margin - target
  const replies: Record<string, string> = {
    '为什么股价上涨，经营却可能走弱？':
      '股价反映多种预期。已披露的收入和成本能算出毛利率，但不能单独解释股价为什么上涨。',
    '提价抵消成本上涨了吗？':
      '毛利率比二季度低了 ' +
      points(prior - margin) +
      '。还需查看单位售价、单位成本和产品结构，才能拆分各自的影响。',
  }
  return (
    <CaseFrame
      title="澄湖制造 · 提价能守住毛利率吗？"
      steps={['立下判断', '核对结果', '记录想法']}
      step={!revealed ? 0 : decision ? 2 : 1}
      reset={reset}
    >
      {!revealed ? (
        <>
          <p>二季报刚刚发布。公司上调了产品售价，原材料价格也在上涨。</p>
          <CaseFigures
            items={[
              ['一季度毛利率', '31.8%'],
              ['二季度毛利率', '32.1%'],
              ['与一季度相比', '+0.3 个百分点'],
            ]}
          />
          <fieldset>
            <legend className="mb-3 font-semibold">三季度单季毛利率至少达到多少，你才认为守住了？</legend>
            <div className="grid grid-cols-3 gap-2">
              {[280, 300, 321].map((v) => (
                <Button
                  key={v}
                  aria-pressed={target === v}
                  variant={target === v ? 'default' : 'outline'}
                  onClick={() => setTarget(v)}
                >
                  {target === v && '✓ '}
                  {v / 10}%
                </Button>
              ))}
            </div>
          </fieldset>
          <Button className="w-full" onClick={() => setRevealed(true)}>
            记下标准，打开三季报
          </Button>
        </>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {outcomes.map((s, i) => (
              <Button
                key={s}
                size="sm"
                variant={i === scenario ? 'secondary' : 'outline'}
                aria-pressed={i === scenario}
                onClick={() => {
                  setScenario(i)
                  setAnswer('')
                  setDecision('')
                }}
              >
                {s}
              </Button>
            ))}
          </div>
          <h2 className="text-lg font-semibold">
            {scenario === 1
              ? '还没披露，暂时不能判断'
              : scenario === 2
                ? '缺少营业成本，无法核算毛利率'
                : (gap >= 0 ? '达标，高于预期 ' : '未达标，低于预期 ') + points(Math.abs(gap))}
          </h2>
          <CaseFigures
            items={[
              ['事前标准', '≥ ' + target / 10 + '%'],
              ['三季度实际', scenario ? '待核实' : margin / 10 + '%'],
              ['较二季度', scenario ? '无法比较' : '−' + points(prior - margin)],
            ]}
          />
          <p>
            同一观察期内，股价上涨 8%，对照指数上涨 12%，个股落后 4 个百分点。
            {scenario ? '股价变化不能替代经营数据。' : '判断股价方向和验证经营预期，答案可以不同。'}
          </p>
          {scenario === 0 && (
            <>
              <details>
                <summary className="cursor-pointer font-medium text-blue-700">核对财报数据</summary>
                <p className="mt-2">
                  虚构合并利润表，金额为万元。前三季度与半年度累计收入分别为 3,000、2,000，累计成本为
                  2,077、1,361。相减得三季度收入 {revenue}、成本 {cost}、毛利 {revenue - cost}。单季毛利率为{' '}
                  {margin / 10}%，前三季度累计毛利率为 30.77%。
                </p>
              </details>
              <div className="space-y-2 rounded-lg bg-blue-50 p-3">
                <h3 className="font-medium">试试追问 · 示例回答</h3>
                {Object.keys(replies).map((q) => (
                  <button
                    key={q}
                    className="block text-left text-blue-800 underline-offset-4 hover:underline"
                    onClick={() => setAnswer(q)}
                  >
                    {q}
                  </button>
                ))}
                {answer && <p className="border-t border-blue-200 pt-2">{replies[answer]}</p>}
              </div>
            </>
          )}
          {!decision ? (
            <div>
              <h3 className="mb-2 font-semibold">接下来，你会怎么做？</h3>
              <div className="flex flex-wrap gap-2">
                {(scenario ? [responses[1]] : responses).map((s, i) => (
                  <Button variant={i === 0 ? 'default' : 'outline'} key={s} onClick={() => setDecision(s)}>
                    {s}
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            <div className="space-y-2 border-t pt-4">
              <h3 className="font-semibold">本次选择 · {decision}</h3>
              <p>
                {decision === responses[0]
                  ? '四季度继续用 ' + target / 10 + '% 做比较，保留本期判断。'
                  : decision === responses[2]
                    ? '本次判断已归档，下一季不再提醒。'
                    : scenario
                      ? '等完整的收入和营业成本披露后再核对。'
                      : '待查明原料价格与产品结构各自的影响，本期结论保留。'}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button asChild>
                  <Link href="/demo/strategy">看一次模拟偏差</Link>
                </Button>
                <Button variant="ghost" onClick={() => setDecision('')}>
                  修改想法
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </CaseFrame>
  )
}

export default function Page() {
  return (
    <Suspense>
      <ResearchCase />
    </Suspense>
  )
}
