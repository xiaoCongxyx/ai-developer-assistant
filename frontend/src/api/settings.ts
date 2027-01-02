import request from "@/utils/request";

export interface PublicSettings {
  llm_base_url: string;
  llm_model: string;
  embedding_model: string;
  qdrant_host: string;
  qdrant_port: number;
  qdrant_collection_name: string;
  /** true=gRPC（需映射 6334）；false=HTTP */
  qdrant_prefer_grpc: boolean;
  /** 每用户时间窗口内最多聊天请求次数（含 stream） */
  chat_rate_limit: number;
  chat_rate_window_seconds: number;
  /** 登录失败限流：窗口内最多失败次数 */
  login_fail_limit: number;
  login_fail_window_seconds: number;
  /** 拼 prompt / 前端发送 history 时的窗口条数 */
  chat_history_max_messages: number;
  /** 自上次摘要后 history 再增加这么多条则重算 */
  chat_history_summary_refresh_every: number;
  /** RAG：相对分数阈值 = 最高分 × 该比例 */
  retrieval_relative_score_ratio: number;
  /** RAG：同一文档最多保留的高分 Chunk 数 */
  retrieval_max_chunks_per_document: number;
  /** RAG：向量检索先取的条数（Top-K） */
  retrieval_top_k: number;
  /** 入库切分：每块最大字符数 */
  chunk_size: number;
  /** 入库切分：相邻块重叠字符数 */
  chunk_overlap: number;
  /** 访问日志：超过该毫秒打 warning */
  access_log_slow_request_ms: number;
  /** Agent：单个工具调用超时秒数 */
  tool_call_timeout_seconds: number;
  /** Agent：失败后再试次数；0=不重试 */
  tool_call_max_retries: number;
  /** Agent 主循环最多工具轮次 */
  agent_max_tool_steps: number;
  /** 需要检索时最多 search 次数 */
  agent_max_search_steps: number;
}

interface PublicSettingsResponse {
  success: boolean;
  settings: PublicSettings;
}

export async function getPublicSettings() {
  return request.get<PublicSettingsResponse, PublicSettingsResponse>("/settings/public");
}
