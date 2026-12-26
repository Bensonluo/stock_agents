// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ReadOnlyNotice } from './ReadOnlyNotice'

describe('ReadOnlyNotice', () => {
  it('states what cannot be added and keeps the setting behind a disclosure', () => {
    render(<ReadOnlyNotice what="跟踪不能新增" />)
    expect(screen.getByRole('status')).toHaveTextContent('当前环境不保存个人记录：跟踪不能新增，已有的研究报告不受影响。')
    const details = screen.getByText('如何开启个人记录').closest('details')
    expect(details).not.toBeNull()
    expect(details).not.toHaveAttribute('open')
    expect(details).toHaveTextContent('RESEARCH_WORKSPACE_MODE')
  })
})
