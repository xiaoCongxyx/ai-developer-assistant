import { describe, expect, it } from 'vitest'
import { parseStreamReferences } from './streamReferences'

describe('parseStreamReferences', () => {
  it('过滤无知识库名、按 score 排序、截断 Top-K，并按文档分组', () => {
    const result = parseStreamReferences(
      [
        {
          chunk_id: 1,
          chunk_index: 0,
          score: 0.5,
          document_name: 'a.md',
          knowledge_base_name: 'kb',
          content: 'low',
        },
        {
          chunk_id: 2,
          chunk_index: 1,
          score: 0.9,
          document_name: 'a.md',
          knowledge_base_name: 'kb',
          content: 'high',
        },
        {
          chunk_id: 3,
          chunk_index: 0,
          score: 0.95,
          document_name: 'b.md',
          knowledge_base_name: null,
          content: 'drop',
        },
      ],
      1,
    )

    // topK=1：只保留全局最高分 chunk_id=2；无 kb 名的被丢弃
    expect(result).toHaveLength(1)
    expect(result[0]?.document_name).toBe('a.md')
    expect(result[0]?.chunks).toHaveLength(1)
    expect(result[0]?.chunks[0]?.chunk_id).toBe('2')
    expect(result[0]?.chunks[0]?.score).toBe(0.9)
  })

  it('同一 chunk_id 只保留一条', () => {
    const result = parseStreamReferences(
      [
        {
          chunk_id: 1,
          score: 0.8,
          document_name: 'a.md',
          knowledge_base_name: 'kb',
        },
        {
          chunk_id: 1,
          score: 0.7,
          document_name: 'a.md',
          knowledge_base_name: 'kb',
        },
      ],
      10,
    )

    expect(result[0]?.chunks).toHaveLength(1)
    expect(result[0]?.chunks[0]?.score).toBe(0.8)
  })
})
