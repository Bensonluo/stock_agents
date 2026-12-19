import { describe, expect, it } from 'vitest'
import { resultMode } from './result-mode'

describe('resultMode', () => {
  it('follows the mode the address states', () => {
    expect(resultMode('react-1', 'react')).toBe('react')
    expect(resultMode('workflow-1', 'pipeline')).toBe('pipeline')
  })

  it('reads an agent run from its own id when the address states no mode', () => {
    expect(resultMode('react-0123456789abcdef', null)).toBe('react')
    expect(resultMode('workflow-0123456789abcdef', null)).toBe('pipeline')
  })

  it('leaves a run with no id on the pipeline page', () => {
    expect(resultMode(null, null)).toBe('pipeline')
  })
})
