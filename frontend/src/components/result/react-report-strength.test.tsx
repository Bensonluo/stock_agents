// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ReactReport } from './ReactReport'

describe('report signal strength', () => {
  it.each([[-0.5], [1.5], [true], [null], [undefined], [NaN], [Infinity], ['0.5']])(
    'shows invalid historical strength %s as unavailable', (confidence) => {
      render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
        AAPL: { action: 'buy', confidence },
      } } } }} />)
      expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    },
  )

  it('retains both inclusive signal strength boundaries', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      LOW: { action: 'hold', confidence: 0 },
      HIGH: { action: 'buy', confidence: 1 },
    } } } }} />)
    expect(screen.getByText('规则信号强度 0%')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 100%')).toBeInTheDocument()
  })

  it('shows absent evidence as unavailable, not as a 50 percent signal', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'hold', decision_status: 'insufficient_data', confidence: null, composite_score: null },
    } } } }} />)
    expect(screen.getByText('暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    expect(screen.queryByText(/50%/)).not.toBeInTheDocument()
  })

  it('suppresses stale price and size fields when a recommendation lacks evidence', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      TEST: { action: 'hold', decision_status: 'insufficient_data', confidence: 0,
        composite_score: 50, entry: 12, stop_loss: 10, take_profit: 15, position_size: 5 },
    } } } }} />)
    expect(screen.getByText('暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    expect(screen.queryByText(/建议买入区|建议仓位|止损价|止盈价|50 \/ 100/)).not.toBeInTheDocument()
  })

  it('preserves a real zero value', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'hold', confidence: 0, composite_score: 0 },
    } } } }} />)
    expect(screen.getByText('规则信号强度 0%')).toBeInTheDocument()
    expect(screen.getByText('0 / 100')).toBeInTheDocument()
  })

  it('recognizes the explicit old empty-analysis fallback without rewriting history', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'hold', confidence: 0.3, composite_score: 50,
        reasoning: 'Insufficient analysis data to derive a recommendation' },
    } } } }} />)
    expect(screen.getByText('暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    expect(screen.queryByText('50 / 100')).not.toBeInTheDocument()
  })

  it('distinguishes a risk-limited recommendation from a neutral hold', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'hold', confidence: 0.5, decision_status: 'risk_limited', entry: 100,
        stop_loss: 80, take_profit: 130, position_size: 0 },
    } } } }} />)
    expect(screen.getByText('风险限制，暂不增加暴露')).toBeInTheDocument()
    expect(screen.queryByText(/建议买入区|建议仓位|止损价|止盈价/)).not.toBeInTheDocument()
  })

  it('labels an assessed hold as a neutral signal', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'hold', confidence: 0.5, decision_status: 'assessed' },
    } } } }} />)
    expect(screen.getByText('当前信号中性')).toBeInTheDocument()
  })

  it('keeps an unknown historical action for audit without presenting price levels or strength', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'do_not_buy', confidence: 0.8, composite_score: 90, entry: 100,
        stop_loss: 80, take_profit: 130, position_size: 10 },
    } } } }} />)
    expect(screen.getByText('暂无法判断')).toBeInTheDocument()
    expect(screen.getByText('原始动作：do_not_buy')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 暂无')).toBeInTheDocument()
    expect(screen.queryByText(/建议买入区|建议仓位|止损价|止盈价|90 \/ 100/)).not.toBeInTheDocument()
  })

  it('keeps moderate buy as a supported action', () => {
    render(<ReactReport answer="" report={{ sections: { recommendations: { by_symbol: {
      AAPL: { action: 'moderate_buy', confidence: 0, composite_score: 0 },
    } } } }} />)
    expect(screen.getByText('买入')).toBeInTheDocument()
    expect(screen.getByText('规则信号强度 0%')).toBeInTheDocument()
    expect(screen.getByText('0 / 100')).toBeInTheDocument()
  })
})
