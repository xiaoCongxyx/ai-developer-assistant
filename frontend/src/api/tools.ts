import request from "@/utils/request";

export interface ToolSummary {
  name: string;
  description: string;
  parameters: {
    type?: string;
    properties?: Record<string, { type?: string; description?: string }>;
    required?: string[];
  };
}

interface ToolListResponse {
  success: boolean;
  tools: ToolSummary[];
}

export async function getTools() {
  // 实际可访问路径是 /tools。带尾部斜杠会 307，浏览器跨域时跟不过去。
  return request.get<ToolListResponse, ToolListResponse>("/tools");
}
