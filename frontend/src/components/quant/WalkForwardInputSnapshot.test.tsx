// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { WalkForwardInputSnapshot as Snapshot } from '@/lib/quant-api'
import { WalkForwardInputSnapshot } from './WalkForwardInputSnapshot'

describe('WalkForwardInputSnapshot', () => {
  it('states limited rerun, missing inputs and code version', () => {
    const snapshot = {
      start: '2025-01-01', end: '2025-02-01', bars: 20, symbols: ['A'],
      panel_fingerprint: 'abc', panel_fingerprint_version: 'v2',
      reproducibility: {
        status: 'rerunnable_from_archive', not_retained: ['corporate_actions'],
        code: { version: 'abc123', dirty: true }, dependencies: { lock_sha256: 'lock123' },
      },
    } as unknown as Snapshot
    render(<WalkForwardInputSnapshot snapshot={snapshot} />)
    expect(screen.getByText('可按归档重跑（受限）')).toBeTruthy()
    expect(screen.getByText('未保留：公司行动')).toBeTruthy()
    expect(screen.getByText('代码版本 abc123（含未提交修改）')).toBeTruthy()
    expect(screen.getByText('依赖锁定文件哈希：lock123')).toBeTruthy()
  })
})
