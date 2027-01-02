import { describe, expect, it } from 'vitest'
import { filterKnowledgeBasesByName } from './knowledgeBase'

describe('filterKnowledgeBasesByName', () => {
  const knowledgeBases = [
    { id: 1, name: 'Vue 文档' },
    { id: 2, name: 'FastAPI 手册' },
    { id: 3, name: 'RAG 笔记' },
  ]

  it('空关键词或只有空格时返回原列表', () => {
    expect(filterKnowledgeBasesByName(knowledgeBases, '')).toEqual(knowledgeBases)
    expect(filterKnowledgeBasesByName(knowledgeBases, '   ')).toEqual(
      knowledgeBases,
    )
  })

  it('按名称部分匹配，忽略大小写', () => {
    expect(filterKnowledgeBasesByName(knowledgeBases, 'fastapi')).toEqual([
      knowledgeBases[1],
    ])
  })

  it('名称中间的片段也能命中', () => {
    expect(filterKnowledgeBasesByName(knowledgeBases, '文档')).toEqual([
      knowledgeBases[0],
    ])
  })

  it('没有匹配时返回空数组', () => {
    expect(filterKnowledgeBasesByName(knowledgeBases, 'PostgreSQL')).toEqual([])
  })
})
