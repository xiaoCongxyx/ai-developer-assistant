/** 与后端 CHAT_HISTORY_MAX_MESSAGES 默认值对齐；只影响请求体，本地消息列表仍完整 */
export const CHAT_HISTORY_MAX_MESSAGES = 20

/** 选了知识库但本轮无引用时的诚实提示（Chat / Agent 共用） */
export const NO_KB_REFERENCES_WARNING =
  '本轮没有知识库引用，回答可能未基于文档检索结果'
