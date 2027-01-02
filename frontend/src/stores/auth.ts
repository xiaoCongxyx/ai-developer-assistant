import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { getMe, login as loginApi, type LoginPayload, type UserInfo } from '@/api/auth'
import { clearAccessToken, getAccessToken, setAccessToken } from '@/utils/authToken'
import { storage } from '@/utils/storage'
import { STORAGE_KEYS } from '@/utils/storage/keys'

export const useAuthStore = defineStore('auth', () => {
  // token 同时进内存，保证 isAuthenticated 对路由守卫是响应式的。
  // 只读 localStorage 时，守卫可能在跳转瞬间仍看到「未登录」又踢回 /login。
  const token = ref<string | null>(getAccessToken())
  const user = ref<UserInfo | null>(null)
  const bootstrapped = ref(false)

  const isAuthenticated = computed(() => !!token.value && !!user.value)

  function persistToken(accessToken: string) {
    setAccessToken(accessToken)
    token.value = accessToken
  }

  function resetSession() {
    clearAccessToken()
    token.value = null
    user.value = null
    // Agent 工作流知识库偏好在页面 ref，不经 Pinia；logout 只清盘即可
    // （Header 会跳 /login，AgentView 卸载，内存值一并丢掉）
    storage.remove(STORAGE_KEYS.AGENT_WORKFLOW_KNOWLEDGE_BASE_ID)
    // Code Agent 模式/语言也是页面偏好；代码正文从未落盘，这里只需清模式和语言
    storage.remove(STORAGE_KEYS.AGENT_CODE_AGENT_MODE)
    storage.remove(STORAGE_KEYS.AGENT_CODE_AGENT_LANGUAGE)
    // 退出/会话失效后清检索范围偏好，避免下一账号继承上一账号选中的知识库
    void import('@/stores/knowledgeBase').then(({ useKnowledgeBaseStore }) => {
      useKnowledgeBaseStore().selectedKnowledgeBaseId = null
    })
    // 同步清本地会话缓存与内存，避免串用户；再登录后由 Login 触发 initConversation
    void import('@/stores/chat').then(({ useChatStore }) => {
      useChatStore().resetLocalSession()
    })
  }

  async function login(payload: LoginPayload) {
    try {
      const tokenResponse = await loginApi(payload)
      const accessToken = tokenResponse.access_token
      if (!accessToken) {
        throw new Error('登录响应缺少 access_token')
      }

      persistToken(accessToken)
      user.value = await getMe()
      return user.value
    } catch (error) {
      // 半截登录只撤 token，不调完整 resetSession：输错密码不应清掉本地会话缓存
      clearAccessToken()
      token.value = null
      user.value = null
      console.error('登录失败', error)
      throw error
    }
  }

  async function fetchMe() {
    if (!token.value) {
      user.value = null
      return null
    }

    try {
      user.value = await getMe()
      return user.value
    } catch (error) {
      resetSession()
      throw error
    }
  }

  async function bootstrap() {
    token.value = getAccessToken()

    if (!token.value) {
      user.value = null
      bootstrapped.value = true
      return
    }

    try {
      await fetchMe()
    } catch {
      // 启动恢复失败不打断整站，保持未登录。
    } finally {
      bootstrapped.value = true
    }
  }

  function logout() {
    resetSession()
  }

  return {
    token,
    user,
    bootstrapped,
    isAuthenticated,
    login,
    fetchMe,
    bootstrap,
    logout,
  }
})
