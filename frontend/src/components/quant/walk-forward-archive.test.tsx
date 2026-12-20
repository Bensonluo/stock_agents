// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { WalkForwardArchive } from './WalkForwardArchive'

afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers() })

describe('walk-forward input archive', () => {
  it('does not display a download when not requested and explains limits', () => {
    const { rerender } = render(<WalkForwardArchive />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    rerender(<WalkForwardArchive archive={{ status: 'too_large', reason: 'raw_size_limit' }} />)
    expect(screen.getByRole('status')).toHaveTextContent('超过大小上限')
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('downloads bytes from the current result and releases the object URL', () => {
    vi.useFakeTimers()
    URL.createObjectURL = vi.fn(() => 'blob:archive')
    URL.revokeObjectURL = vi.fn()
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    render(<WalkForwardArchive archive={{ status: 'ready', base64: 'UEs=', format: 'zip', bytes: 2 }} />)
    fireEvent.click(screen.getByRole('button', { name: '下载所显示结果的行情输入档案' }))
    expect(URL.createObjectURL).toHaveBeenCalledOnce()
    expect(click).toHaveBeenCalledOnce()
    vi.runAllTimers()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:archive')
  })
})
