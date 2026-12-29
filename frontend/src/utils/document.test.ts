import { describe, expect, it } from 'vitest'
import { canReprocessDocument, documentReprocessLabel } from './document'

describe('canReprocessDocument', () => {
  it('失败和已完成的文档可以重新处理', () => {
    expect(canReprocessDocument('failed')).toBe(true)
    expect(canReprocessDocument('completed')).toBe(true)
  })

  it('排队中和处理中的文档不能重新处理', () => {
    expect(canReprocessDocument('pending')).toBe(false)
    expect(canReprocessDocument('processing')).toBe(false)
  })
})

describe('documentReprocessLabel', () => {
  it('已完成文档显示重新处理', () => {
    expect(documentReprocessLabel('completed')).toBe('重新处理')
  })

  it('失败文档显示重试', () => {
    expect(documentReprocessLabel('failed')).toBe('重试')
  })
})
