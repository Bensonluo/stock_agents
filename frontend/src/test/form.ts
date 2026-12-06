import { fireEvent } from '@testing-library/react'

/**
 * Enters a value that the field's own bounds would stop, so that the form's own check
 * is what refuses it.
 *
 * A browser does not dispatch `submit` while a control sits outside its min, max or
 * step, and jsdom's `requestSubmit` does the same (its `HTMLFormElement-impl` returns
 * before the event when `reportValidity()` is false). A test that enters such a value
 * into the field as it stands therefore never reaches the form's handler, and waits
 * for an error that cannot appear. With the bounds taken off the field first, the
 * value reaches the handler and the form's check is what stands between it and the
 * request.
 */
export function enterOutsideBounds(field: HTMLElement, value: string): void {
  for (const attribute of ['max', 'min', 'step']) field.removeAttribute(attribute)
  fireEvent.change(field, { target: { value } })
}
