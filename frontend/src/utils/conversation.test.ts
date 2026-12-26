import { describe, expect, it } from 'vitest'
import {
  CONVERSATION_TITLE_MAX_LENGTH,
  validateConversationTitle,
} from './conversation'

describe('validateConversationTitle', () => {
  it('去掉首尾空格后有内容且不超过上限时通过', () => {
    expect(validateConversationTitle('  项目周报  ')).toBe(true)
  })

  it('空字符串或只有空格时失败', () => {
    expect(validateConversationTitle('')).toBe('标题不能为空')
    expect(validateConversationTitle('   ')).toBe('标题不能为空')
  })

  it('超过 200 字时失败', () => {
    const tooLong = 'a'.repeat(CONVERSATION_TITLE_MAX_LENGTH + 1)
    expect(validateConversationTitle(tooLong)).toBe(
      `标题不能超过 ${CONVERSATION_TITLE_MAX_LENGTH} 字`,
    )
  })

  it('刚好 200 字时通过', () => {
    const exact = 'a'.repeat(CONVERSATION_TITLE_MAX_LENGTH)
    expect(validateConversationTitle(exact)).toBe(true)
  })
})
