// @vitest-environment jsdom
import { act, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ElapsedNote } from './elapsed-note'

afterEach(() => vi.useRealTimers())

describe('ElapsedNote', () => {
  it('states nothing while idle and counts the seconds once a run starts', () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
    const started = new Date('2026-12-26T10:00:00').getTime()
    vi.setSystemTime(started)
    const { rerender } = render(<ElapsedNote active={false} />)
    const line = screen.getByText('', { selector: 'p' })
    expect(line.textContent).toBe('')

    rerender(<ElapsedNote active />)
    expect(line.textContent).toContain('已用时 0 秒')
    // The interval's state update is a React update: it is flushed inside act.
    act(() => vi.advanceTimersByTime(4_000))
    expect(line.textContent).toContain('已用时 4 秒')

    rerender(<ElapsedNote active={false} />)
    expect(line.textContent).toBe('')
  })
})
