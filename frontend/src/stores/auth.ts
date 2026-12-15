import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { getMe, login as loginApi, type LoginPayload, type UserInfo } from '@/api/auth'
import { clearAccessToken, getAccessToken, setAccessToken } from '@/utils/authToken'

export const useAuthStore = defineStore('auth', () => {
  // 当前用户信息
  const user = ref<UserInfo | null>(null)
  // 是否已加载
  const bootstrapped = ref(false)

  // 是否已认证
  const isAuthenticated = computed(() => !!getAccessToken() && !!user.value)

  // 登录
  async function login(payload: LoginPayload) {
    try {
      // 登录接口
      const tokenResponse = await loginApi(payload)
      // 设置 access token
      setAccessToken(tokenResponse.access_token)
      // 登录后立刻拉画像，页面才能显示用户名。
      user.value = await getMe()
      return user.value
    } catch (error) {
      console.error('登录失败', error)
      throw error
    }
  }

  // 获取当前用户信息
  async function fetchMe() {
    // 如果 token 不存在，则清空用户信息
    if (!getAccessToken()) {
      user.value = null
      return null
    }

    try {
      // 获取当前用户信息
      user.value = await getMe()
      return user.value
    } catch (error) {
      // token 失效时清掉，避免后续请求一直带坏 token。
      clearAccessToken()
      user.value = null
      throw error
    }
  }

  // 启动恢复会话
  async function bootstrap() {
    // 应用启动时调用一次：有 token 就尝试恢复会话。
    if (!getAccessToken()) {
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

  // 登出
  function logout() {
    clearAccessToken()
    user.value = null
  }

  return {
    login,
    fetchMe,
    bootstrap,
    logout,
    isAuthenticated,
    user,
    bootstrapped,
  }

})