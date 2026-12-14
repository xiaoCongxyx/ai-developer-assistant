import request from '@/utils/request'

export interface ReadyResponse {
  success: boolean
  status: string
  checks: Record<string, string>
}

export function getReady() {
  return request.get<ReadyResponse, ReadyResponse>('/ready')
}
