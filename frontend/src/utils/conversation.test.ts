import { describe, expect, it } from 'vitest'
import {
  CONVERSATION_TITLE_MAX_LENGTH,
  filterConversationsByTitle,
  generateTitle,
  isDefaultConversationTitle,
  sortConversationsByUpdatedAtDesc,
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

describe('generateTitle', () => {
  it('去掉首尾空格并合并中间多余空白', () => {
    expect(generateTitle('  hello   world  ')).toBe('hello world')
  })

  it('不超过 20 字时原样返回', () => {
    expect(generateTitle('12345678901234567890')).toBe('12345678901234567890')
  })

  it('超过 20 字时截断并加省略号', () => {
    expect(generateTitle('123456789012345678901')).toBe('12345678901234567890...')
  })
})

describe('isDefaultConversationTitle', () => {
  it('识别当前默认标题和旧本地标题', () => {
    expect(isDefaultConversationTitle('新对话')).toBe(true)
    expect(isDefaultConversationTitle('新聊天')).toBe(true)
  })

  it('用户改过的标题不是默认标题', () => {
    expect(isDefaultConversationTitle('项目周报')).toBe(false)
  })
})

describe('filterConversationsByTitle', () => {
  const conversations = [
    { title: 'Vue 入门' },
    { title: 'FastAPI 鉴权' },
    { title: 'RAG 检索' },
  ]

  it('空关键词或只有空格时返回原列表', () => {
    expect(filterConversationsByTitle(conversations, '')).toEqual(conversations)
    expect(filterConversationsByTitle(conversations, '   ')).toEqual(conversations)
  })

  it('忽略大小写并匹配标题片段', () => {
    expect(filterConversationsByTitle(conversations, 'vue')).toEqual([
      { title: 'Vue 入门' },
    ])
    expect(filterConversationsByTitle(conversations, '  API  ')).toEqual([
      { title: 'FastAPI 鉴权' },
    ])
  })

  it('没有匹配项时返回空数组', () => {
    expect(filterConversationsByTitle(conversations, 'Redis')).toEqual([])
  })
})

describe('sortConversationsByUpdatedAtDesc', () => {
  it('更新时间新的排在前面', () => {
    const conversations = [
      { title: '旧会话', updatedAt: '2026-12-01T00:00:00.000Z' },
      { title: '新会话', updatedAt: '2026-12-26T00:00:00.000Z' },
    ]

    expect(sortConversationsByUpdatedAtDesc(conversations)).toEqual([
      { title: '新会话', updatedAt: '2026-12-26T00:00:00.000Z' },
      { title: '旧会话', updatedAt: '2026-12-01T00:00:00.000Z' },
    ])
  })

  it('不改传入的原数组', () => {
    const conversations = [
      { title: '旧会话', updatedAt: '2026-12-01T00:00:00.000Z' },
      { title: '新会话', updatedAt: '2026-12-26T00:00:00.000Z' },
    ]

    sortConversationsByUpdatedAtDesc(conversations)

    expect(conversations[0]?.title).toBe('旧会话')
  })
})
