// @vitest-environment jsdom
import { useRef } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { useSlashToFocus } from './search-shortcut'

function Search() {
  const ref = useRef<HTMLInputElement>(null)
  useSlashToFocus(ref)
  return (
    <>
      <input ref={ref} aria-label="搜索" defaultValue="600519" />
      <textarea aria-label="笔记" />
    </>
  )
}

describe('useSlashToFocus', () => {
  it('focuses the search field on a bare slash pressed outside any field, and selects its text', () => {
    render(<Search />)
    const search = screen.getByRole<HTMLInputElement>('textbox', { name: '搜索' })
    fireEvent.keyDown(document.body, { key: '/' })
    expect(search).toHaveFocus()
    expect(search.selectionStart).toBe(0)
    expect(search.selectionEnd).toBe(6)
  })

  it('leaves a slash alone while another field is being typed in', () => {
    render(<Search />)
    const notes = screen.getByRole('textbox', { name: '笔记' })
    notes.focus()
    fireEvent.keyDown(notes, { key: '/' })
    expect(notes).toHaveFocus()
  })

  it('leaves a slash alone with a modifier, while composing, or while a dialog is open', () => {
    render(<Search />)
    const search = screen.getByRole('textbox', { name: '搜索' })
    fireEvent.keyDown(document.body, { key: '/', shiftKey: true })
    expect(search).not.toHaveFocus()
    fireEvent.keyDown(document.body, { key: '/', isComposing: true })
    expect(search).not.toHaveFocus()

    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    dialog.setAttribute('aria-modal', 'true')
    document.body.appendChild(dialog)
    fireEvent.keyDown(document.body, { key: '/' })
    expect(search).not.toHaveFocus()
    dialog.remove()
  })
})
