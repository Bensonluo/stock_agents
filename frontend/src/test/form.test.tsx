// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { expect, it, vi } from 'vitest'
import { enterOutsideBounds } from './form'

function BoundedForm({ onSubmit }: { onSubmit: (value: string) => void }) {
  const [value, setValue] = useState('0')
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(value)
      }}
    >
      <label htmlFor="share">Share</label>
      <input
        id="share"
        type="number"
        min={0}
        max={0.99}
        step={0.001}
        value={value}
        onChange={(event) => setValue(event.target.value)}
      />
      <button type="submit">Run</button>
    </form>
  )
}

it('holds a submit while a control is outside its bounds, and lets it through from the helper', () => {
  const onSubmit = vi.fn()
  render(<BoundedForm onSubmit={onSubmit} />)
  const field = screen.getByLabelText('Share')
  const run = screen.getByRole('button', { name: 'Run' })

  // The premise of the helper: a value the field's own bounds stop never reaches the
  // form's handler, as in a browser.
  fireEvent.change(field, { target: { value: '1' } })
  fireEvent.click(run)
  expect(onSubmit).not.toHaveBeenCalled()

  enterOutsideBounds(field, '1')
  fireEvent.click(run)
  expect(onSubmit).toHaveBeenCalledWith('1')
})
