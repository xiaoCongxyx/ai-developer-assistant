import { describe, expect, it } from 'vitest'
import { filterPromptsByName } from './prompt'

describe('filterPromptsByName', () => {
  const prompts = [
    { id: 1, name: '客服助手' },
    { id: 2, name: 'Code Review' },
    { id: 3, name: 'RAG 问答' },
  ]

  it('空关键词或只有空格时返回原列表', () => {
    expect(filterPromptsByName(prompts, '')).toEqual(prompts)
    expect(filterPromptsByName(prompts, '   ')).toEqual(prompts)
  })

  it('按名称部分匹配，忽略大小写', () => {
    expect(filterPromptsByName(prompts, 'code')).toEqual([prompts[1]])
  })

  it('名称中间的片段也能命中', () => {
    expect(filterPromptsByName(prompts, '助手')).toEqual([prompts[0]])
  })

  it('没有匹配时返回空数组', () => {
    expect(filterPromptsByName(prompts, 'Redis')).toEqual([])
  })
})
