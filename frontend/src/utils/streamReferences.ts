import type { Reference } from '@/types/chat'

/** 流式 [REFERENCES] 里单条原始引用（按文档分组之前的扁平结构） */
export interface StreamRawReference {
  chunk_id: number
  chunk_index?: number
  score: number
  content?: string
  document_name?: string
  knowledge_base_name?: string | null
}

/**
 * 把流式协议里的扁平引用收成按文档分组的 Reference[]。
 * 纯函数：无 Pinia / DOM，便于单测与面试讲清「解析与 UI 分离」。
 */
export function parseStreamReferences(
  rawReferences: StreamRawReference[],
  topK: number,
): Reference[] {
  // 1. 过滤掉没有知识库名称的引用（避免历史脏数据）
  const filtered = rawReferences.filter((ref) => ref.knowledge_base_name != null)

  // 按 chunk_id 去重（同一个片段只保留一条）
  const seen = new Set<number>()
  const uniqueReferences = filtered.filter((ref) => {
    if (seen.has(ref.chunk_id)) return false
    seen.add(ref.chunk_id)
    return true
  })

  // 按相似度降序，展示条数跟公开配置 Top-K 对齐
  const sorted = uniqueReferences.sort((a, b) => b.score - a.score)
  const topRefs = sorted.slice(0, topK)

  // 按文档名称分组聚合
  return Object.values(
    topRefs.reduce<Record<string, Reference>>((acc, ref) => {
      const docName = ref.document_name || '未知文档'

      if (!acc[docName]) {
        acc[docName] = {
          document_name: docName,
          knowledge_base_name: ref.knowledge_base_name ?? '',
          chunks: [],
        }
      }

      acc[docName].chunks.push({
        chunk_id: String(ref.chunk_id),
        chunk_index: ref.chunk_index ?? 0,
        score: ref.score,
        content: ref.content,
      })

      return acc
    }, {}),
  )
}
