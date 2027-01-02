export const STORAGE_KEYS = {
  CHAT: 'ai-developer-assistant-chat',
  DOCUMENT_JOBS_AUTO_REFRESH: 'ai-developer-assistant-document-jobs-auto-refresh',
  /** Chat 顶栏当前选中的知识库 ID；null/缺省表示「全部知识库」 */
  SELECTED_KNOWLEDGE_BASE_ID: 'ai-developer-assistant-selected-knowledge-base-id',
  /** Agent 示例工作流可选知识库；空字符串表示不限制 */
  AGENT_WORKFLOW_KNOWLEDGE_BASE_ID: 'ai-developer-assistant-agent-workflow-kb-id',
  /** Agent Code Agent 模式：explain_code | generate_code */
  AGENT_CODE_AGENT_MODE: 'ai-developer-assistant-agent-code-agent-mode',
  /** Agent Code Agent 语言；非法或空时页面回落 python */
  AGENT_CODE_AGENT_LANGUAGE: 'ai-developer-assistant-agent-code-agent-language',
} as const
