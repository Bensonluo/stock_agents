'use client'

import { Suspense, useState } from 'react'
import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { CaseFrame, CaseFigures } from '@/components/demo/CaseFrame'

function StrategyCase() {
  const [phase, setPhase] = useState(0)
  const [minimum, setMinimum] = useState(500)
  const [weekly, setWeekly] = useState(false)
  const notional = 100 * 4
  const blocked = notional < minimum
  return (
    <CaseFrame
      title="模拟跟跑 · 为什么少买了一笔？"
      steps={['选方案', '看差异', '查执行']}
      step={phase}
      reset={() => {
        setPhase(0)
        setMinimum(500)
        setWeekly(false)
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        {['V1 · 每月', 'V2 · 每周'].map((s, i) => (
          <Button
            key={s}
            variant={weekly === !!i ? 'default' : 'outline'}
            aria-pressed={weekly === !!i}
            onClick={() => {
              setWeekly(!!i)
              setPhase(0)
            }}
          >
            {s}
          </Button>
        ))}
      </div>
      <p>
        固定防御组合 · A 股 · {weekly ? '每周' : '每月'}
        调仓。选取一次两版都需要调仓的日期，查看一笔未成交的模拟订单。
      </p>
      <CaseFigures
        items={[
          ['模拟资金', '¥100,000'],
          ['目标买入', '100 股'],
          ['每股试算价', '¥4.00'],
        ]}
      />
      {phase === 0 ? (
        <Button onClick={() => setPhase(1)}>比较历史回测与账户条件</Button>
      ) : (
        <>
          <h2 className="text-base font-semibold">回测没有最低金额限制，模拟账户有</h2>
          <p>
            这笔开仓金额为 ¥{notional}
            。按整手交易，现金充足，假设其他限制都通过。只改变最低交易金额，观察一条规则怎样影响买入。
          </p>
          <fieldset>
            <legend className="mb-2 font-medium">账户最低交易金额</legend>
            <div className="flex flex-wrap gap-2">
              {[500, 400, 0].map((m) => (
                <Button
                  key={m}
                  variant={m === minimum ? 'default' : 'outline'}
                  aria-pressed={m === minimum}
                  onClick={() => setMinimum(m)}
                >
                  ¥{m}
                </Button>
              ))}
            </div>
          </fieldset>
          {phase === 1 ? (
            <Button onClick={() => setPhase(2)}>查看模拟执行</Button>
          ) : (
            <>
              <div className="space-y-2 rounded-lg bg-blue-50 p-4">
                <h2 className="text-base font-semibold">
                  {blocked ? '未成交 · 低于最低交易金额' : '试算通过 · 可买入 100 股'}
                </h2>
                <p>
                  ¥{notional} {blocked ? '<' : '≥'} ¥{minimum}，
                  {blocked ? '少买 100 股。这笔目标未形成订单。' : '满足当前金额限制。此处只演示最低金额规则。'}
                </p>
                <button className="font-medium text-blue-800 hover:underline" onClick={() => setPhase(0)}>
                  回到方案 {weekly ? 'V2' : 'V1'}
                </button>
              </div>
              <p>本次为合成试算，没有创建账户或提交委托。真实交易中的流动性和费用未验证。</p>
              <Button asChild variant="outline">
                <Link href="/demo/research">体验一次财报复查</Link>
              </Button>
            </>
          )}
        </>
      )}
    </CaseFrame>
  )
}

export default function Page() {
  return (
    <Suspense>
      <StrategyCase />
    </Suspense>
  )
}
