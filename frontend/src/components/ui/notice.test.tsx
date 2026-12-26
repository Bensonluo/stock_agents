// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Notice } from '@/components/ui/notice'

describe('Notice action', () => {
  it('renders an action under the message and runs it when pressed', () => {
    const retry = vi.fn()
    render(<Notice tone="error" role="alert" action={<button onClick={retry}>重试</button>}>工作台加载失败</Notice>)
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(retry).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('alert')).toHaveTextContent('工作台加载失败')
  })

  it('renders no action row without one', () => {
    const { container } = render(<Notice>只有一句话</Notice>)
    expect(container.querySelector('button')).toBeNull()
  })
})
