import Link from 'next/link'
import { backtestHref, researchHref } from '@/lib/research-links'

// The two deeper readings of one stock, named where the stock is listed. Each
// link keeps a 24px-high target on a touch screen; the negative margin keeps
// the table row the height it had.
export function ResearchLinks({ symbol }: { symbol: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-xs">
      <Link href={researchHref(symbol)} className="inline-flex min-h-6 items-center py-1 -my-1 text-blue-600 hover:underline">
        个股研究
      </Link>
      <Link href={backtestHref(symbol)} className="inline-flex min-h-6 items-center py-1 -my-1 text-blue-600 hover:underline">
        个股回测
      </Link>
    </span>
  )
}
