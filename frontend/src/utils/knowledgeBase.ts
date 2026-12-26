/**
 * 知识库列表按名称做本地过滤。
 * 知识库已经在 Pinia 里，搜索不必再打后端。
 * 只返回过滤结果，不改传入数组。
 * 空关键词（含只有空格）返回原列表，表示「不过滤」。
 */
export const filterKnowledgeBasesByName = <T extends { name: string }>(
  knowledgeBases: T[],
  keyword: string,
): T[] => {
  const query = keyword.trim().toLowerCase()
  if (!query) return knowledgeBases
  return knowledgeBases.filter((item) =>
    item.name.toLowerCase().includes(query),
  )
}
