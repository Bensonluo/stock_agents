// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { SentimentAnalysis } from './SentimentAnalysis'
import { RiskAssessment } from './RiskAssessment'
import { ReactReport } from './ReactReport'

describe('missing evidence', () => {
  it('does not turn an empty sentiment aggregate into a neutral zero', () => {
    render(<SentimentAnalysis data={{ overall_sentiment: {
      sentiment: 'neutral', score: 0, articles_analyzed: 0,
    } }} />)
    expect(screen.getByText('暂无')).toBeInTheDocument()
    expect(screen.queryByText('中性')).not.toBeInTheDocument()
    expect(screen.queryByText(/情绪得分/)).not.toBeInTheDocument()
  })

  it('preserves observed neutral sentiment and a real zero score', () => {
    render(<SentimentAnalysis data={{ overall_sentiment: {
      sentiment: 'neutral', score: 0, articles_analyzed: 1,
    } }} />)
    expect(screen.getByText('中性')).toBeInTheDocument()
    expect(screen.getByText('0.00')).toBeInTheDocument()
  })

  it('distinguishes an unknown risk level from medium and a real numeric zero', () => {
    const { rerender } = render(<RiskAssessment data={{ overall_risk_level: 'insufficient_data' }} />)
    expect(screen.getByText('暂无')).toBeInTheDocument()
    expect(screen.queryByText('中等风险')).not.toBeInTheDocument()
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
    rerender(<RiskAssessment data={{ overall_risk_level: 0 }} />)
    expect(screen.getByText('低风险')).toBeInTheDocument()
    rerender(<RiskAssessment data={{ overall_risk_level: 'medium' }} />)
    expect(screen.getByText('中等风险')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '中等风险 50 / 100' }).firstElementChild?.className).toContain('bg-amber-500')
  })

  it('colours the risk bar by level instead of the brand blue', () => {
    const { rerender } = render(<RiskAssessment data={{ overall_risk_level: 'high' }} />)
    const fill = () => screen.getByRole('img').firstElementChild?.className ?? ''
    expect(fill()).toContain('bg-red-500')
    rerender(<RiskAssessment data={{ overall_risk_level: 'low' }} />)
    expect(fill()).toContain('bg-green-500')
  })

  it('shows missing quote change as unavailable and retains a real zero', () => {
    const { rerender } = render(<ReactReport answer="" report={{ sections: { overview: {
      market_summary: { TEST: { current_price: null, change_percent: null } },
    } } }} />)
    const label = screen.getByText('涨跌幅')
    expect(within(label.parentElement as HTMLElement).getByText('暂无')).toBeInTheDocument()
    expect(screen.queryByText('+-%')).not.toBeInTheDocument()
    rerender(<ReactReport answer="" report={{ sections: { overview: {
      market_summary: { TEST: { current_price: 10, change_percent: 0 } },
    } } }} />)
    expect(screen.getByText('+0.00%')).toBeInTheDocument()
  })

  it('renders unknown risk in old and new React reports without fabricating a level', () => {
    render(<ReactReport answer="" report={{ sections: { risk_analysis: {
      overall_risk: 'insufficient_data', by_symbol: { TEST: { risk_level: null, risk_score: null } },
    } } }} />)
    expect(screen.getAllByText('暂无')).toHaveLength(2)
    expect(screen.queryByText('风险分')).not.toBeInTheDocument()
  })
})
