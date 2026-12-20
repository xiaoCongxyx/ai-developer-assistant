/**
 * 判断错误是否来自用户主动取消请求。
 * - axios + AbortSignal → 常见 code: ERR_CANCELED
 * - fetch + AbortSignal → DOMException name: AbortError
 * 面试点：取消 ≠ 业务失败，统一在一处识别，页面只做分支。
 */
export function isRequestAborted(error: unknown): boolean {
  if (typeof error === 'object' && error !== null && 'code' in error) {
    if ((error as { code?: string }).code === 'ERR_CANCELED') return true
  }
  return error instanceof DOMException && error.name === 'AbortError'
}
