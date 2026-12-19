// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { CalibrationGroups } from './CalibrationGroups'
import type { ConfidenceCalibrationGroupsResponse } from '@/lib/utils'

const sample: ConfidenceCalibrationGroupsResponse = {
  method: 'legacy_calibration_by_source_and_formula',
  horizon_bars: 20,
  records_examined: 6,
  caveat: 'internal english caveat',
  groups: [
    {
      method: 'brier_reliability', horizon_bars: 20,
      source: 'react', formula_version: null, formula_version_known: false,
      records_examined: 4, runs_evaluated: 0, runs_pending_maturity: 1,
      runs_skipped: 2, runs_duplicate: 1, predictions: 0,
      status: 'insufficient_history', caveat: 'internal english caveat',
      runs_skipped_reasons: { missing_or_invalid_strength: 1, malformed_result: 1 },
      claim_counts: {
        examined: 4, evaluated: 0, pending_maturity: 1,
        missing_or_unusable_price_history: 1, duplicate_record: 1, duplicate_claim: 1,
      },
    },
    {
      method: 'brier_reliability', horizon_bars: 20,
      source: 'pipeline', formula_version: 'v1', formula_version_known: true,
      records_examined: 2, runs_evaluated: 1, runs_pending_maturity: 0,
      runs_skipped: 1, runs_duplicate: 0, predictions: 3, brier_score: 0.12,
      status: 'ok', caveat: 'internal english caveat',
      runs_skipped_reasons: { no_directional_action: 1 },
    },
  ],
}

describe('CalibrationGroups', () => {
  it('reports unknown versions, samples, exclusion reasons and legacy timing without english reasons', () => {
    render(<CalibrationGroups data={sample} />)
    const section = screen.getByRole('region', { name: '按来源和公式版本分组' })
    expect(within(section).getByText('智能体研究 · 公式版本未记录')).toBeInTheDocument()
    expect(within(section).getByText('分析流水线 · 公式版本 v1')).toBeInTheDocument()
    expect(within(section).getByText(/检查 4 条记录/)).toHaveTextContent('待成熟 1 条')
    expect(within(section).getByText(/历史不足以计算 Brier 分/)).toBeInTheDocument()
    expect(within(section).getByText('缺少有效信号强度 · 1 条')).toBeInTheDocument()
    expect(within(section).getByText('记录格式无法读取 · 1 条')).toBeInTheDocument()
    expect(within(section).getByText(/判断条目 4 个/)).toHaveTextContent('待成熟 1 个')
    expect(within(section).getByText('行情缺失或不能用于回放 · 1 个判断')).toBeInTheDocument()
    expect(within(section).getByText('来自重复记录 · 1 个判断')).toBeInTheDocument()
    expect(within(section).getByText('与其他记录中的判断重复 · 1 个判断')).toBeInTheDocument()
    expect(within(section).getByText(/任务创建日期取价/)).toBeInTheDocument()
    expect(within(section).queryByText(/internal english caveat/)).not.toBeInTheDocument()
    expect(within(section).getByText(/Brier 分 0.12/)).toBeInTheDocument()
  })

  it('shows an explicit empty state', () => {
    render(<CalibrationGroups data={{ ...sample, records_examined: 0, groups: [] }} />)
    expect(screen.getByText('暂无可分组的历史记录。')).toBeInTheDocument()
  })
})
