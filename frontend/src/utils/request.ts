import axios from 'axios'
import { getAccessToken } from './authToken'

const request = axios.create({
  baseURL: 'http://127.0.0.1:8000',
  timeout: 10000,
})

// 请求拦截器
request.interceptors.request.use(
  (config) => {
    const token = getAccessToken()
    if (token) {
      // AxiosHeaders / 普通对象都兼容。
      if (typeof config.headers?.set === 'function') {
        config.headers.set('Authorization', `Bearer ${token}`)
      } else {
        config.headers = config.headers ?? {}
        config.headers.Authorization = `Bearer ${token}`
      }
    }
    return config
  },
  (error) => Promise.reject(error),
)

function getBearerTokenFromConfig(error: {
  config?: { headers?: { Authorization?: unknown; get?: (name: string) => unknown } }
}) {
  const headers = error.config?.headers
  const raw =
    typeof headers?.get === 'function'
      ? headers.get('Authorization')
      : headers?.Authorization
  const authHeader = String(raw ?? '')
  if (!authHeader.toLowerCase().startsWith('bearer ')) {
    return ''
  }
  return authHeader.slice('Bearer '.length).trim()
}

// 响应拦截器
request.interceptors.response.use(
  (response) => response.data,
  (error) => {
    console.error('API Error', error)

    const status = error.response?.status
    const url = String(error.config?.url ?? '')
    // 登录失败也是 401，不能当成「会话过期」清掉刚要登录的流程。
    const isAuthCredentialRequest =
      url.includes('/auth/login') || url.includes('/auth/register')

    if (status === 401 && !isAuthCredentialRequest) {
      const requestToken = getBearerTokenFromConfig(error)
      const currentToken = getAccessToken()

      // 只清理「这次失败请求用的那个 token」。
      // 通过 store.logout 同时清内存 token，避免守卫读到半清状态。
      if (requestToken && currentToken === requestToken) {
        void import('@/stores/auth').then(({ useAuthStore }) => {
          const authStore = useAuthStore()
          if (authStore.token === requestToken) {
            authStore.logout()
          }
        })
      }

      const onAuthPage =
        window.location.pathname.startsWith('/login') ||
        window.location.pathname.startsWith('/register')
      if (!onAuthPage) {
        const redirect = encodeURIComponent(
          window.location.pathname + window.location.search,
        )
        window.location.assign(`/login?redirect=${redirect}`)
      }
    }

    return Promise.reject(error)
  },
)

export default request
