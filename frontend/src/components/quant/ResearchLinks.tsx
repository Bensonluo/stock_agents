import Link from 'next/link'
import { backtestHref, researchHref } from '@/lib/research-links'

// The two deeper readings of one stock, named where the stock is listed.
export function ResearchLinks({ symbol }: { symbol: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-xs">
      <Link href={researchHref(symbol)} className="text-blue-600 hover:underline">
        个股研究
      </Link>
      <Link href={backtestHref(symbol)} className="text-blue-600 hover:underline">
        个股回测
      </Link>
    </span>
  )
}
