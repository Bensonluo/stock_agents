// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { research, type Detail } from '@/lib/research-api'
import { TrackingDetail } from './TrackingDetail'
import fixture from './fixtures/tracking-detail-q3.json'

vi.mock('./Workspace', () => ({
  useWorkspace: () => ({ workspace: { mode: 'single', writable: true, workspace_id: 'local' } }),
  WorkspaceNotice: () => null,
}))

afterEach(() => { cleanup(); vi.restoreAllMocks() })

function show(data: Detail) {
  vi.spyOn(research, 'detail').mockResolvedValue(data)
  render(<TrackingDetail id={data.watch_item.id} />)
}

it('shows the saved Q3 evidence and its prior quarter', async () => {
  show(fixture as Detail)
  expect(await screen.findByText('数值：28.4%')).toBeInTheDocument()
  expect(screen.getByText('相对基准：-1.6 个百分点')).toBeInTheDocument()
  expect(screen.getByText('相对上期：-3.7 个百分点（2026Q2：32.1%）')).toBeInTheDocument()
  expect(screen.queryByText(/条件按一个报告期生效/)).not.toBeInTheDocument()
})

it.each([
  ['first_quarter_of_record', '记录里没有上一季度的数值'],
  ['not_visible_at_check', '上一季度的数值在检查时尚未可见'],
  ['not_comparable', '与上一季度的口径不可比'],
] as const)('explains unavailable evidence: %s', async (reason, description) => {
  const data = structuredClone(fixture) as Detail
  const check = data.checks.find(c => c.target_period === '2026Q3')!
  check.evidence!.previous_quarter_difference = null
  check.evidence!.previous_quarter_unavailable = reason
  data.rule!.target_period = null
  show(data)
  expect(await screen.findByText(`相对上期：未提供（${description}）`)).toBeInTheDocument()
  expect(screen.getByText('条件按一个报告期生效：该期披露并核对后进入复查，更正观察期结束后不再自动检查；要继续跟踪下一期，请在复查里用“修订”建立新的条件。')).toBeInTheDocument()
})

it('does not recalculate when saved evidence explicitly has no comparison', async () => {
  const data = structuredClone(fixture) as Detail
  const check = data.checks.find(c => c.target_period === '2026Q3')!
  check.evidence!.previous_quarter_difference = null
  check.evidence!.previous_quarter_unavailable = null
  data.checks.push({ ...check, id: 'old-q2', target_period: '2026Q2', checked_at: '2026-10-19T09:00:00+00:00', evidence: { ...check.evidence!, value: '0.321' } })
  show(data)
  expect(await screen.findByText('相对上期：未提供')).toBeInTheDocument()
})

it('falls back to a comparable saved check for older evidence', async () => {
  const data = structuredClone(fixture) as Detail
  const check = data.checks.find(c => c.target_period === '2026Q3')!
  delete check.evidence!.previous_quarter_difference
  delete check.evidence!.previous_quarter_unavailable
  data.checks.push({ ...check, id: 'old-q2', target_period: '2026Q2', checked_at: '2026-10-19T09:00:00+00:00', evidence: { ...check.evidence!, value: '0.321' } })
  show(data)
  expect(await screen.findByText('相对上期：-3.7 个百分点')).toBeInTheDocument()
})
