// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { WalkForwardArchive } from './WalkForwardArchive'

it('labels the downloaded archive as a limited rerun', () => {
  render(<WalkForwardArchive archive={{ status: 'ready', base64: 'AA==' }} />)
  expect(screen.getByText('可按归档重跑（受限）')).toBeTruthy()
  expect(screen.getByRole('button', { name: '下载所显示结果的行情输入档案' })).toBeTruthy()
})
