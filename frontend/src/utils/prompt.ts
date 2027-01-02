/**
 * Prompt 列表按名称做本地过滤。
 * Prompt 已经在 Pinia 里，搜索不必再打后端。
 * 只返回过滤结果，不改传入数组。
 * 空关键词（含只有空格）返回原列表，表示「不过滤」。
 */
export const filterPromptsByName = <T extends { name: string }>(
  prompts: T[],
  keyword: string,
): T[] => {
  const query = keyword.trim().toLowerCase()
  if (!query) return prompts
  return prompts.filter((item) =>
    item.name.toLowerCase().includes(query),
  )
}
