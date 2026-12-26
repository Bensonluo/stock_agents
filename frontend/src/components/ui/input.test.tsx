// @vitest-environment jsdom
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Input } from '@/components/ui/input'

describe('Input keyboard hint', () => {
  it('asks for the numeric keypad on a number field', () => {
    expect(render(<Input type="number" />).getByRole('spinbutton')).toHaveAttribute('inputmode', 'decimal')
  })

  it('leaves a text field alone and keeps the keypad a caller names', () => {
    expect(render(<Input type="text" />).getByRole('textbox')).not.toHaveAttribute('inputmode')
    expect(render(<Input type="number" inputMode="numeric" />).getByRole('spinbutton')).toHaveAttribute('inputmode', 'numeric')
  })
})
