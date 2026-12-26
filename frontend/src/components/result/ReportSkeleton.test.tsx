// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ReportSkeleton } from './ReportSkeleton'

describe('ReportSkeleton', () => {
  it('tells assistive technology that a report is loading', () => {
    render(<ReportSkeleton />)
    expect(screen.getByRole('status').textContent).toBe('正在加载报告')
  })
})
