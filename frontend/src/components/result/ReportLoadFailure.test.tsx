// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ReportLoadFailure } from '@/components/result/ReportLoadFailure'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }))

describe('ReportLoadFailure', () => {
  it('offers a retry that runs the loader again, beside the two ways out', () => {
    const retry = vi.fn()
    render(<ReportLoadFailure message="HTTP 502" onRetry={retry} />)
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(retry).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('link', { name: '查看历史记录' })).toHaveAttribute('href', '/history')
    expect(screen.getByRole('link', { name: '开始新分析' })).toHaveAttribute('href', '/')
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  })

  it('offers no retry for a record that will not come back', () => {
    render(<ReportLoadFailure message="未找到分析结果" />)
    expect(screen.queryByRole('button', { name: '重试' })).toBeNull()
    expect(screen.getByRole('link', { name: '开始新分析' })).toBeInTheDocument()
  })

  it('reads a missing agent run in Chinese under a heading that says what happened', () => {
    render(<ReportLoadFailure message="Analysis not found or still processing" onRetry={vi.fn()} />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('没有找到这份报告')
    expect(screen.getByText(/还在运行中/)).toBeInTheDocument()
  })
})
