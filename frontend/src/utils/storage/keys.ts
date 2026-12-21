export const STORAGE_KEYS = {
  CHAT: 'ai-developer-assistant-chat',
  DOCUMENT_JOBS_AUTO_REFRESH: 'ai-developer-assistant-document-jobs-auto-refresh',
  /** Chat 顶栏当前选中的知识库 ID；null/缺省表示「全部知识库」 */
  SELECTED_KNOWLEDGE_BASE_ID: 'ai-developer-assistant-selected-knowledge-base-id',
  /** Agent 示例工作流可选知识库；空字符串表示不限制 */
  AGENT_WORKFLOW_KNOWLEDGE_BASE_ID: 'ai-developer-assistant-agent-workflow-kb-id',
} as const
