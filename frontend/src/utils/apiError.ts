/**
 * 把 axios 错误收成用户可读文案（detail + 可选 429 秒数 + request_id）。
 * 面试点：错误展示契约集中一处，页面只负责塞进 UI。
 */
export function formatAxiosApiError(
  error: unknown,
  fallback: string,
): string {
  const ax = error as {
    response?: {
      status?: number
      data?: { detail?: unknown }
      headers?: Record<string, unknown>
    }
  }
  const status = ax.response?.status
  const detail = ax.response?.data?.detail
  let message =
    typeof detail === 'string' && detail.trim() ? detail : fallback

  if (status === 429) {
    const retryAfter = Number(ax.response?.headers?.['retry-after'])
    if (
      Number.isFinite(retryAfter) &&
      retryAfter > 0 &&
      !message.includes(`${retryAfter} 秒`)
    ) {
      message = `${message}（请 ${retryAfter} 秒后再试）`
    }
  }

  // axios 把头名规范成小写
  const requestId = ax.response?.headers?.['x-request-id']
  if (typeof requestId === 'string' && requestId && !message.includes(requestId)) {
    message = `${message}（request_id: ${requestId}）`
  }
  return message
}
