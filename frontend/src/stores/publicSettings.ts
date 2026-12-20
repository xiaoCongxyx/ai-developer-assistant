import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { getPublicSettings, type PublicSettings } from '@/api/settings'
import { CHAT_HISTORY_MAX_MESSAGES } from '@/constants/chat'

/** 与后端 RETRIEVAL_TOP_K 默认对齐；配置未就绪时的展示兜底 */
const DEFAULT_RETRIEVAL_TOP_K = 5

/**
 * 公开运行时配置的共享缓存。
 * Chat / Settings 等多页共用一次请求，避免各自打 /settings/public。
 */
export const usePublicSettingsStore = defineStore('publicSettings', () => {
  const settings = ref<PublicSettings | null>(null)
  const loadError = ref('')
  const loading = ref(false)

  // 进行中的请求：多页同时 loadOnce 时共用同一个 Promise，避免打两次
  let inflight: Promise<void> | null = null

  /** Chat 发送 history 用的窗口；配置未就绪时回落本地常量 */
  const historyMaxMessages = computed(() => {
    const n = settings.value?.chat_history_max_messages
    return typeof n === 'number' && n > 0 ? n : CHAT_HISTORY_MAX_MESSAGES
  })

  /** Chat 引用展示条数；与公开配置 retrieval_top_k 对齐 */
  const retrievalTopK = computed(() => {
    const n = settings.value?.retrieval_top_k
    return typeof n === 'number' && n > 0 ? n : DEFAULT_RETRIEVAL_TOP_K
  })

  async function loadOnce(options?: { force?: boolean }) {
    if (settings.value && !options?.force) return
    if (inflight) return inflight

    loading.value = true
    loadError.value = ''
    inflight = (async () => {
      try {
        const res = await getPublicSettings()
        settings.value = res.settings
      } catch {
        loadError.value = '配置加载失败，请确认后端已启动'
        // 不把 settings 清掉：force 刷新失败时仍保留上次成功值
      } finally {
        loading.value = false
        inflight = null
      }
    })()
    return inflight
  }

  return { settings, loading, loadError, historyMaxMessages, retrievalTopK, loadOnce }
})
