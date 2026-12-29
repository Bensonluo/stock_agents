'use client'

import { Suspense } from 'react'
import { useSearchParams } from 'next/navigation'
import PortfolioPage from '@/components/portfolio/PortfolioPage'

function PortfolioRoute() {
  const params = useSearchParams()
  const portfolioId = params.get('portfolio_id')
  const limitId = params.get('limit_id')
  return <PortfolioPage key={JSON.stringify([portfolioId, limitId])} portfolioId={portfolioId} limitId={limitId} />
}

export default function Page() {
  return <Suspense><PortfolioRoute /></Suspense>
}
