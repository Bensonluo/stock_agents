import { describe, expect, it } from 'vitest'
import { toolLabel } from './tool-names'

const NAMES = { analyze_technical: '技术分析', generate_report: '生成报告' }

describe('toolLabel', () => {
  it('reads a tool through the Chinese names a result states', () => {
    expect(toolLabel('analyze_technical', NAMES)).toBe('技术分析')
  })

  it('keeps the key of a tool the result names only so, and of a result stating no names', () => {
    expect(toolLabel('some_other_tool', NAMES)).toBe('some_other_tool')
    expect(toolLabel('analyze_technical', undefined)).toBe('analyze_technical')
  })
})
