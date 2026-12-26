// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { SignedScoreBar } from './SignedScoreBar'

const fill = () => screen.getByRole('img').querySelectorAll('span')[1] as HTMLElement

describe('SignedScoreBar', () => {
  it('fills from the centre to the right for a positive score', () => {
    render(<SignedScoreBar score={20} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('偏多 20 / 100')
    expect(fill().style.left).toBe('50%')
    expect(fill().style.width).toBe('10%')
  })

  it('fills from the centre to the left for a negative score', () => {
    render(<SignedScoreBar score={-65} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('偏空 65 / 100')
    expect(fill().style.right).toBe('50%')
    expect(fill().style.width).toBe('32.5%')
  })

  it('draws no fill at zero and caps a score beyond the scale', () => {
    const { unmount } = render(<SignedScoreBar score={0} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('中性 0 / 100')
    expect(screen.getByRole('img').querySelectorAll('span')).toHaveLength(1)
    unmount()
    render(<SignedScoreBar score={140} />)
    expect(fill().style.width).toBe('50%')
  })
})
