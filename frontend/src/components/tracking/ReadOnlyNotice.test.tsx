// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ReadOnlyNotice } from './ReadOnlyNotice'

describe('ReadOnlyNotice', () => {
  it('states what cannot be added and explains the scope without exposing deployment settings', () => {
    render(<ReadOnlyNotice what="跟踪不能新增" />)
    expect(screen.getByRole('status')).toHaveTextContent('当前环境不保存个人记录：跟踪不能新增，已有的研究报告不受影响。')
    expect(screen.getByRole('status')).toHaveTextContent('本次体验')
    expect(screen.getByRole('status')).not.toHaveTextContent(/RESEARCH_WORKSPACE_MODE|\.env/)
  })
})
