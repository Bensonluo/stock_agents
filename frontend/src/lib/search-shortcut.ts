import { useEffect, type RefObject } from 'react'

type Key = {
  key: string
  ctrlKey?: boolean
  metaKey?: boolean
  altKey?: boolean
  shiftKey?: boolean
  isComposing?: boolean
  target: unknown
  preventDefault: () => void
}

/** Whether a key press is the bare slash, typed outside anything that takes typing. */
export function isBareSlashOutsideFields(event: Key) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return false
  // A slash an input method is composing belongs to the text being typed.
  if (event.isComposing) return false
  if (document.querySelector('[role="dialog"][aria-modal="true"]')) return false
  const target = event.target
  if (!(target instanceof HTMLElement)) return true
  if (target.isContentEditable) return false
  return !/^(INPUT|TEXTAREA|SELECT)$/i.test(target.tagName)
}

/**
 * Moves focus to a search field when the bare slash key is pressed, the way
 * GitHub and Gmail do. A slash typed inside another field, or while a dialog
 * is open, is left alone.
 */
export function useSlashToFocus(ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!isBareSlashOutsideFields(event)) return
      const field = ref.current
      if (!field) return
      event.preventDefault()
      field.focus()
      if (field instanceof HTMLInputElement) field.select()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [ref])
}
