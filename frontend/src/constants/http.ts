/**
 * axios 默认超时（毫秒）：列表 / CRUD 等短请求。
 * 失败应尽快暴露；不要为迁就上传/LLM 而抬高全局默认。
 */
export const DEFAULT_REQUEST_TIMEOUT_MS = 10_000

/**
 * 长请求超时（毫秒）。
 * axios 全局默认 10s 适合 CRUD；上传 / 工具试跑（含调模型）需要更长。
 * 面试点：按接口覆盖 timeout，不要抬高全局默认拖慢失败发现。
 */
export const LONG_REQUEST_TIMEOUT_MS = 60_000
