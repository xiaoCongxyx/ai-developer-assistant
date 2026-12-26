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
 * 侧栏搜索：标题或本地消息正文命中都保留。
 * 只返回新数组，不改传入的 conversations。
 * 空关键词（含只有空格）返回原列表，表示「不过滤」。
 * 还没从后端灌历史的会话，本地可能只有欢迎语，正文搜索会漏掉，这是这一步的边界。
 * 欢迎语几乎每条会话都有，不参与正文匹配，避免搜「欢迎」时整表都出来。
 */
export const filterConversations = <
  T extends {
    title: string
    messages: { content: string; isWelcome?: boolean }[]
  },
>(
  conversations: T[],
  keyword: string,
): T[] => {
  const query = keyword.trim().toLowerCase()
  if (!query) return conversations
  return conversations.filter((item) => {
    if (item.title.toLowerCase().includes(query)) return true
    return item.messages.some(
      (message) =>
        !message.isWelcome && message.content.toLowerCase().includes(query),
    )
  })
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
