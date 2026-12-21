import { getAccessToken } from "@/utils/authToken"

// 前端真正传给后端的消息，不需要携带 id、createdAt、loading 等 UI 信息。
// 这些属于前端状态，而不是 LLM 对话数据。
// 在 API 层定义了独立的 DTO，避免前后端数据模型强耦合。
export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}
export interface ChatRequest {
  // 当前用户正在发送的问题
  message: string
  // 当前问题之前的历史消息
  history: ChatMessage[]
  // 不传时后端不按知识库过滤，会在全部知识库中检索。
  knowledge_base_id?: number
  /** 可选；传入后端会话 id 时流式结束后会落库本轮消息 */
  conversation_id?: number
}

function chatApiBaseUrl(): string {
  // 与 axios request 一致：构建期注入，缺省回落本机 API
  return import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
}

/** 流式聊天可选配置：取消由页面 AbortController 持有 */
export type StreamChatOptions = {
  signal?: AbortSignal
}

// 流式聊天：fetch 不走 axios 拦截器，必须手动带 Bearer，否则后端 401。
export const streamChatMessage = async (
  data: ChatRequest,
  onChunk: (chunk: string) => void,
  options?: StreamChatOptions,
) => {
  const { signal } = options ?? {}
  const token = getAccessToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Request-ID': crypto.randomUUID(),
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  const response = await fetch(
    `${chatApiBaseUrl()}/chat/stream`,
    {
      method: 'POST',
      headers,
      body: JSON.stringify(data),
      signal,
    },
  )

  if (!response.ok) {
    // 尽量带上后端 detail，方便区分 401/429/5xx
    let detail = ''
    try {
      const errBody = await response.json()
      if (typeof errBody?.detail === 'string') detail = errBody.detail
    } catch {
      // 非 JSON 响应忽略
    }
    // fetch 没有 axios 的 response.status；挂到 Error 上供页面分支（如 429 限流）
    // requestId：与后端访问日志 / X-Request-ID 对单（面试点：流式也要能联调）
    const err = new Error(detail || `HTTP ERROR: ${response.status}`) as Error & {
      status?: number
      retryAfter?: number
      requestId?: string
    }
    err.status = response.status
    const retryAfterRaw = response.headers.get('Retry-After')
    if (retryAfterRaw) {
      const n = Number(retryAfterRaw)
      if (Number.isFinite(n) && n > 0) err.retryAfter = n
    }
    const requestId = response.headers.get('X-Request-ID')
    if (requestId) err.requestId = requestId
    throw err
  }

  // 与 axios 拦截器对齐：开发环境对单 request_id；生产不刷屏
  if (import.meta.env.DEV) {
    const requestId = response.headers.get('X-Request-ID')
    if (requestId) {
      console.debug('[api]', 'POST', '/chat/stream', 'request_id=', requestId)
    }
  }

  if (!response.body) {
    throw new Error('ReadableStream 不存在')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      const chunk = decoder.decode(value, { stream: true })
      onChunk(chunk)
    }
  } catch (error) {
    reader.releaseLock()
    throw error
  }
}
