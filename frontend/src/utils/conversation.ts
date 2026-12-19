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