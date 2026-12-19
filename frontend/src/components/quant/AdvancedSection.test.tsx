// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { AdvancedSection } from './AdvancedSection'

function Host({ onRead }: { onRead: (value: string) => void }) {
  const [value, setValue] = useState('0.01')
  return (
    <AdvancedSection summary="换手死区 0.01">
      <label htmlFor="deadband">换手死区 (0.01 = 1%)</label>
      <input id="deadband" value={value} onChange={(e) => { setValue(e.target.value); onRead(e.target.value) }} />
    </AdvancedSection>
  )
}

describe('AdvancedSection', () => {
  it('keeps its fields closed until asked for, and says what they hold', () => {
    render(<Host onRead={vi.fn()} />)

    const toggle = screen.getByRole('button', { name: /交易规则与高级选项/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByLabelText('换手死区 (0.01 = 1%)')).not.toBeVisible()
  })

  it('opens on request and keeps a value typed before it was closed', () => {
    const onRead = vi.fn()
    render(<Host onRead={onRead} />)
    fireEvent.click(screen.getByRole('button', { name: /交易规则与高级选项/ }))

    const toggle = screen.getByRole('button', { name: /交易规则与高级选项/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const field = screen.getByLabelText('换手死区 (0.01 = 1%)')
    expect(field).toBeVisible()
    fireEvent.change(field, { target: { value: '0.02' } })
    fireEvent.click(toggle)
    fireEvent.click(toggle)
    expect(screen.getByLabelText('换手死区 (0.01 = 1%)')).toHaveProperty('value', '0.02')
  })
})
