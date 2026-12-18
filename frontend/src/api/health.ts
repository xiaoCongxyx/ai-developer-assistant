import request from '@/utils/request'

/** /ready 附带的队列软指标；积压或 worker stale 不单独导致 503 */
export interface ReadyQueueSoftMetrics {
  pending?: number
  dead?: number
  worker?: 'ok' | 'stale' | string
  worker_count?: number
  worker_ids?: string[]
  error?: string
}

export interface ReadyResponse {
  success: boolean
  status: string
  checks: Record<string, string>
  queue?: ReadyQueueSoftMetrics
}

export function getReady() {
  return request.get<ReadyResponse, ReadyResponse>('/ready')
}
