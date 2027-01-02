/**
 * 文档队列运维 API（stats / 死信列表 / 重放 / 清理）。
 * 与后端 /document-jobs/* 对齐；页面层下一步再接。
 */
import request from '@/utils/request'

export type DocumentJobStats = {
  pending: number
  dead: number
  worker: 'ok' | 'stale'
  worker_count: number
  worker_ids: string[]
}

export type DeadLetterItem = {
  document_id: number
  missing: boolean
  knowledge_base_id?: number
  name?: string
  status?: string
  error_message?: string | null
}

export type DeadLetterResponse = {
  count: number
  document_ids: number[]
  items: DeadLetterItem[]
}

export type DeadLetterPurgeResponse = {
  purged: { document_id: number; removed: number }[]
  purged_count: number
}

/** 主队列 + 死信 + worker 心跳总览 */
export const getDocumentJobStats = async () => {
  return await request.get<DocumentJobStats, DocumentJobStats>(
    '/document-jobs/stats',
  )
}

/** 死信列表（含文档摘要；幽灵 id 为 missing） */
export const getDeadLetter = async (limit = 50) => {
  return await request.get<DeadLetterResponse, DeadLetterResponse>(
    '/document-jobs/dead-letter',
    { params: { limit } },
  )
}

/** 从死信重放一条：重置 pending 并入主队列（FIFO 队头） */
export const replayDeadLetter = async () => {
  return await request.post<
    { document_id: number; status: string },
    { document_id: number; status: string }
  >('/document-jobs/dead-letter/replay')
}

/** 按文档 id 从死信重放一条（运维挑单条，不必先弹出队头） */
export const replayDeadLetterById = async (documentId: number) => {
  return await request.post<
    { document_id: number; status: string },
    { document_id: number; status: string }
  >(`/document-jobs/dead-letter/${documentId}/replay`)
}

/** 批量清理 DB 已不存在的幽灵死信项 */
export const purgeMissingDeadLetter = async (limit = 50) => {
  return await request.post<DeadLetterPurgeResponse, DeadLetterPurgeResponse>(
    '/document-jobs/dead-letter/purge-missing',
    null,
    { params: { limit } },
  )
}

/** 清理单条幽灵死信项（文档仍存在会 400） */
export const removeDeadLetterItem = async (documentId: number) => {
  return await request.delete<
    { document_id: number; removed: number },
    { document_id: number; removed: number }
  >(`/document-jobs/dead-letter/${documentId}`)
}
