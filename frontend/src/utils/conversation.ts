export const generateTitle = (content: string) => {
  // 去除首位空格 合并多余空白
  const title = content.trim().replace(/\s+/g, ' ')

  if(title.length <= 20) {
    return title
  }

  return title.slice(0, 20) + '...'
}

/** 尚未被用户/首条消息命名过的默认标题（兼容旧本地「新聊天」） */
export const isDefaultConversationTitle = (title: string) =>
  title === '新对话' || title === '新聊天'

/** 会话标题上限与后端 ConversationUpdate.max_length 对齐 */
export const CONVERSATION_TITLE_MAX_LENGTH = 200

/**
 * 给 ElMessageBox.prompt 的 inputValidator 用。
 * 返回 true 表示通过；返回字符串会显示在输入框下方，对话框不关闭。
 */
export const validateConversationTitle = (value: string): true | string => {
  const title = value.trim()
  if (!title) return '标题不能为空'
  if (title.length > CONVERSATION_TITLE_MAX_LENGTH) {
    return `标题不能超过 ${CONVERSATION_TITLE_MAX_LENGTH} 字`
  }
  return true
}

/**
 * 侧栏按标题过滤会话。
 * 只返回新数组，不改传入的 conversations，避免把 store 里的原列表滤掉。
 * 空关键词（含只有空格）返回原列表，表示「不过滤」。
 */
export const filterConversationsByTitle = <T extends { title: string }>(
  conversations: T[],
  keyword: string,
): T[] => {
  const query = keyword.trim().toLowerCase()
  if (!query) return conversations
  return conversations.filter((item) => item.title.toLowerCase().includes(query))
}

/**
 * 按最近更新时间倒序。返回新数组，不改传入列表。
 * Array.sort 会改原数组；先展开再排，避免把 Pinia 里的会话顺序直接改掉。
 */
export const sortConversationsByUpdatedAtDesc = <T extends { updatedAt: string }>(
  conversations: T[],
): T[] => {
  return [...conversations].sort(
    (a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt),
  )
}
