import { expect, it } from 'vitest'
import { notRetainedZh } from './reproducibility-zh'

it('names what an archive does not retain in Chinese and keeps an unknown key', () => {
  expect(
    notRetainedZh(['provider_raw_responses', 'corporate_actions', 'adjustment_convention', 'something_new'])
  ).toBe('供应商原始数据、公司行动、复权口径、something_new')
})
