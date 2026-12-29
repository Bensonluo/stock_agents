import Link from 'next/link'
import { Notice } from '@/components/ui/notice'

export function ReadOnlyNotice({ what, from }: { what: string; from?: 'watchlist' | 'reviews' | 'portfolio' | 'inbox' }) {
  return (
    <Notice tone="info" role="status">
      <p>当前环境不保存个人记录：{what}，已有的研究报告不受影响。</p>
      <p className="mt-1 text-xs">虚构案例仅供本次体验，不会写入个人记录。</p>
      {from && <Link className="mt-2 inline-flex font-medium text-blue-800 hover:underline" href={`/demo/${from === 'portfolio' ? 'strategy' : 'research'}?from=${from}`}>{from === 'portfolio' ? '看一次模拟偏差' : '体验一次财报复查'}</Link>}
    </Notice>
  )
}
