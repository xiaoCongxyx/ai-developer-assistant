import { ref, watch } from 'vue'
import { defineStore } from 'pinia'

import type {
  CreateKnowledgeBaseData,
  KnowledgeBase,
  UpdateKnowledgeBaseData,
} from '@/types/knowledgeBase'

import {
  getKnowledgeBases,
  createKnowledgeBase as createKnowledgeBaseApi,
  updateKnowledgeBase as updateKnowledgeBaseApi,
  deleteKnowledgeBase as deleteKnowledgeBaseApi,
} from '@/api/knowledgeBase'
import { storage } from '@/utils/storage'
import { STORAGE_KEYS } from '@/utils/storage/keys'

export const useKnowledgeBaseStore = defineStore('knowledgeBase', () => {
  // 知识库列表
  const knowledgeBases = ref<KnowledgeBase[]>([])

  // 📌 加载状态
  const loading = ref(false)

  // 对话页当前选中的知识库。
  // 放在知识库 store，而不是聊天 store：这是检索范围，不是某一条消息。
  // null 表示用户没指定，请求不带 ID，后端检索全部知识库。
  // 刷新后从 localStorage 恢复，避免每次重选。
  const savedSelectedId = storage.get<number | null>(
    STORAGE_KEYS.SELECTED_KNOWLEDGE_BASE_ID,
  )
  const selectedKnowledgeBaseId = ref<number | null>(
    typeof savedSelectedId === 'number' &&
      Number.isInteger(savedSelectedId) &&
      savedSelectedId > 0
      ? savedSelectedId
      : null,
  )

  // 选中变化即落盘；清成 null 也要写入，否则刷新会读到旧 ID
  watch(selectedKnowledgeBaseId, (id) => {
    storage.set(STORAGE_KEYS.SELECTED_KNOWLEDGE_BASE_ID, id)
  })

  // 获取知识库列表
  const fetchKnowledgeBases = async () => {
    loading.value = true

    try {
      knowledgeBases.value = await getKnowledgeBases()

      // 检查选中的知识库是否还存在
      const stillExists = knowledgeBases.value.some(
        (item) => item.id === selectedKnowledgeBaseId.value,
      )
      // 如果不存在，则清空选中的知识库 ID
      if (!stillExists) {
        selectedKnowledgeBaseId.value = null
      }
    } catch (error) {
      console.error('获取知识库列表失败:', error)
      knowledgeBases.value = [] // 兜底清空
    } finally {
      loading.value = false
    }
  }

  // 创建知识库
  const createKnowledgeBase = async (data: CreateKnowledgeBaseData) => {
    try {
      const knowledgeBase = await createKnowledgeBaseApi(data)
      knowledgeBases.value.unshift(knowledgeBase)
      return knowledgeBase
    } catch (err) {
      console.error('[知识库] 创建失败：', err)
      throw err
    }
  }

  // 📌 更新知识库
  const updateKnowledgeBase = async (knowledgeBaseId: number, data: UpdateKnowledgeBaseData) => {
    try {
      const knowledgeBase = await updateKnowledgeBaseApi(knowledgeBaseId, data)

      const index = knowledgeBases.value.findIndex((v) => v.id === knowledgeBaseId)

      if (index !== -1) {
        knowledgeBases.value[index] = knowledgeBase
      }
      return knowledgeBase
    } catch (err) {
      console.error('[知识库] 更新失败：', err)
      throw err
    }
  }

  // 📌 删除知识库
  const deleteKnowledgeBase = async (knowledgeBaseId: number) => {
    try {
      await deleteKnowledgeBaseApi(knowledgeBaseId)
      // API 删除成功才移除本地项
      const index = knowledgeBases.value.findIndex((item) => item.id === knowledgeBaseId)
      if (index !== -1) {
        knowledgeBases.value.splice(index, 1)
      }
      if (selectedKnowledgeBaseId.value === knowledgeBaseId) {
        selectedKnowledgeBaseId.value = null
      }
    } catch (err) {
      console.error('[知识库] 删除失败：', err)
      throw err
    }
  }

  return {
    knowledgeBases,
    loading,
    selectedKnowledgeBaseId,
    fetchKnowledgeBases,
    createKnowledgeBase,
    updateKnowledgeBase,
    deleteKnowledgeBase,
  }
})
