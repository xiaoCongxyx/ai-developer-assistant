import { LONG_REQUEST_TIMEOUT_MS } from '@/constants/http'
import request from '@/utils/request'

import type { Document } from '@/types/document'

/**
 * 获取指定知识库下的所有文档
 * @param knowledgeBaseId 知识库 ID
 */
export const getDocuments = async (knowledgeBaseId: number) => {
  const res = await request.get<Document[], Document[]>(
    `/knowledge-bases/${knowledgeBaseId}/documents`,
  )

  return res
}

/**
 * 删除文档
 * @param knowledgeBaseId 知识库 ID
 * @param documentId 文档 ID
 */
export const deleteDocument = async (knowledgeBaseId: number, documentId: number) => {
  return await request.delete(`/knowledge-bases/${knowledgeBaseId}/documents/${documentId}`)
}

/**
 * 批量删除文档
 * @param knowledgeBaseId 知识库 ID
 * @param documentIds 文档 ID 集合
 */
export const batchDeleteDocuments = async (knowledgeBaseId: number, documentIds: number[]) => {
  return await request.post(
    `/knowledge-bases/${knowledgeBaseId}/documents/batch-delete`,
    documentIds,
  )
}

/** 上传可选配置：取消与进度都由调用方持有生命周期 */
export type UploadDocumentOptions = {
  signal?: AbortSignal
  onProgress?: (percent: number) => void
}

/**
 * 上传文档
 * @param knowledgeBaseId 知识库 ID
 * @param file 待上传文件对象
 * @param options 可选：signal / onProgress（仅 HTTP 上传阶段）
 */
export const uploadDocument = async (
  knowledgeBaseId: number,
  file: File,
  options?: UploadDocumentOptions,
) => {
  const { signal, onProgress } = options ?? {}
  const formData = new FormData()
  // 文件上传必须使用 multipart/form-data。
  formData.append('file', file)

  const res = await request.post<Document, Document>(
    `/knowledge-bases/${knowledgeBaseId}/documents/upload`,
    formData,
    {
      signal,
      // 上传比普通 CRUD 慢；覆盖全局 10s，避免大文件慢网误超时
      //（与 executeTool 单独加长超时同一思路；索引仍是异步，这里只覆盖「文件送达 API」）
      timeout: LONG_REQUEST_TIMEOUT_MS,
      // axios 上传进度：loaded/total → 百分比；total 缺失时不瞎报
      onUploadProgress: (event) => {
        if (!onProgress) return
        const total = event.total
        if (!total || total <= 0) return
        const percent = Math.min(100, Math.round((event.loaded / total) * 100))
        onProgress(percent)
      },
    },
  )

  return res
}

/**
 * 重新上传
 * @param knowledgeBaseId 知识库 ID
 * @param documentId 文档 ID
 */
export const retryDocument = async (knowledgeBaseId: number, documentId: number) => {
  // POST 无 body；必须 await，与其它 document API 一致
  return await request.post<Document, Document>(
    `/knowledge-bases/${knowledgeBaseId}/documents/${documentId}/retry`,
  )
}
