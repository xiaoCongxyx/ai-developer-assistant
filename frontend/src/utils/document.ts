import type { DocumentStatus } from '@/types/document'

/**
 * 失败文档可以重试；已完成文档可以按新的切分规则重新处理。
 * pending / processing 正在排队或处理中，不能再提交。
 */
export const canReprocessDocument = (status: DocumentStatus): boolean =>
  status === 'failed' || status === 'completed'

/** 失败文档显示「重试」，已完成文档显示「重新处理」 */
export const documentReprocessLabel = (status: DocumentStatus): string =>
  status === 'completed' ? '重新处理' : '重试'
