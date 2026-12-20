// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { CalibrationGroups } from './CalibrationGroups'
import type { ConfidenceCalibrationGroupsResponse } from '@/lib/utils'

const group = {
  method: 'brier_reliability', horizon_bars: 20, caveat: '旧版口径',
  status: 'ok' as const, formula_version: null, formula_version_known: false,
  records_examined: 1, runs_evaluated: 1, runs_pending_maturity: 0,
  runs_skipped: 0, runs_duplicate: 0, predictions: 1, brier_score: 0.04,
  runs_skipped_reasons: {},
}

const fixture: ConfidenceCalibrationGroupsResponse = {
  method: 'legacy_calibration_by_source_and_formula', horizon_bars: 20,
  records_examined: 12, caveat: '旧版口径',
  groups: [
    { ...group, source: 'pipeline', formula_version: 'v1', formula_version_known: true },
    { ...group, source: 'react' },
    {
      ...group, source: 'unknown', records_examined: 10, runs_evaluated: 3,
      runs_skipped: 3, runs_duplicate: 4, predictions: 3,
      runs_skipped_reasons: { missing_or_conflicting_decisions: 3 },
      claim_counts: { examined: 8, evaluated: 3, pending_maturity: 0,
        duplicate_record: 4, conflicting_decision: 1 },
    },
  ],
}

describe('CalibrationGroups', () => {
  it('shows automatic research and the candidate reconciliation without counting retries twice', () => {
    render(<CalibrationGroups data={{ ...fixture, groups: [{
      ...group, source: 'daily', formula_version: 'decision-v0-test', formula_version_known: true,
      reconciliation: { candidates: 3, counted: 1, pending_maturity: 1, excluded: 1, balanced: true },
      claim_counts: { examined: 4, evaluated: 1, pending_maturity: 1, conflicting_decision: 1, duplicate_record: 1 },
    }] }} />)
    expect(screen.getByText('自动研究 · 公式版本 decision-v0-test')).toBeTruthy()
    expect(screen.getByText('计入 1 + 待成熟 1 + 排除 1 = 去重后候选 3')).toBeTruthy()
    expect(screen.getByText('来自重复记录 · 1 个判断')).toBeTruthy()
    expect(screen.getByText('判断与报告冲突 · 1 个判断')).toBeTruthy()
  })

  it('separates source, record exclusions and claim exclusions from reopened history', () => {
    render(<CalibrationGroups data={fixture} />)
    expect(screen.getByText('分析流水线 · 公式版本 v1')).toBeTruthy()
    expect(screen.getByText('智能体研究 · 公式版本未记录')).toBeTruthy()
    expect(screen.getByText('来源未记录 · 公式版本未记录')).toBeTruthy()
    expect(screen.getByText(/检查 10 条记录 · 已评估 3 条/).textContent)
      .toContain('待成熟 0 条 · 跳过 3 条 · 重复 4 条')
    const recordReasons = within(screen.getByLabelText('记录排除原因'))
    expect(recordReasons.getAllByText('判断缺失或与报告冲突 · 3 条')).toHaveLength(1)
    const claims = within(screen.getByLabelText('判断条目统计'))
    expect(claims.getByText(/判断条目 8 个 · 已评估 3 个/)).toBeTruthy()
    expect(claims.getAllByText('来自重复记录 · 4 个判断')).toHaveLength(1)
    expect(claims.getAllByText('判断与报告冲突 · 1 个判断')).toHaveLength(1)
  })

  it('names an invalid composite score at both record and claim granularity', () => {
    render(<CalibrationGroups data={{ ...fixture, groups: [{
      ...group, source: 'unknown', status: 'insufficient_history', predictions: 0,
      runs_evaluated: 0, runs_skipped: 1,
      runs_skipped_reasons: { invalid_composite_score: 1 },
      claim_counts: { examined: 1, invalid_composite_score: 1 },
    }] }} />)
    expect(within(screen.getByLabelText('记录排除原因')).getByText('综合分无效 · 1 条')).toBeTruthy()
    expect(within(screen.getByLabelText('判断条目统计')).getByText('综合分无效 · 1 个判断')).toBeTruthy()
  })
})
