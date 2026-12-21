import { LONG_REQUEST_TIMEOUT_MS } from "@/constants/http";
import request from "@/utils/request";

// 工具摘要。
export interface ToolSummary {
  name: string;
  description: string;
  parameters: {
    type?: string;
    properties?: Record<string, { type?: string; description?: string }>;
    required?: string[];
  };
  // 是否允许在 Agent 页试跑。策略由后端决定。
  tryable: boolean;
}

// 获取当前进程已注册的工具列表。
interface ToolListResponse {
  success: boolean;
  tools: ToolSummary[];
}

// 工具引用。
export interface ToolReference {
  chunk_id?: number;
  document_name?: string;
  knowledge_base_name?: string;
  score?: number;
  content?: string;
}

// 获取当前进程已注册的工具列表。
export async function getTools() {
  // 实际可访问路径是 /tools。带尾部斜杠会 307，浏览器跨域时跟不过去。
  return request.get<ToolListResponse, ToolListResponse>("/tools");
}

// 工具执行响应。
interface ToolExecuteResponse {
  success: boolean;
  name: string;
  content: string;
  references: ToolReference[] | null;
}

/** 工具执行可选配置：取消由页面 AbortController 持有 */
export type ExecuteToolOptions = {
  signal?: AbortSignal
}

// 试跑一个已注册工具。
// options.signal：可选，与 Chat / 上传同一套 Abort 思路。
export async function executeTool(
  name: string,
  arguments_: Record<string, unknown> = {},
  options?: ExecuteToolOptions,
) {
  const { signal } = options ?? {}
  // 解释代码要等模型，单独加长超时；列表等短请求仍用全局 10 秒。
  return request.post<ToolExecuteResponse, ToolExecuteResponse>(
    "/tools/execute",
    {
      name,
      arguments: arguments_,
    },
    {
      timeout: LONG_REQUEST_TIMEOUT_MS,
      signal,
    },
  );
}
