import { DEFAULT_REQUEST_TIMEOUT_MS } from '@/constants/http'
import axios from 'axios'
import { getAccessToken } from './authToken'

// 与后端 X-Request-ID 对齐，便于控制台和 docker logs 对单号。
function createRequestId(): string {
  return crypto.randomUUID()
}

// AxiosHeaders / 普通对象都兼容。
function setHeader(
  headers: { set?: (name: string, value: string) => void } | Record<string, unknown> | undefined,
  name: string,
  value: string,
) {
  if (typeof headers?.set === 'function') {
    headers.set(name, value)
    return headers
  }
  const h = (headers ?? {}) as Record<string, string>
  h[name] = value
  return h
}

const request = axios.create({
  // 构建期注入；未配置时回退本机 API，方便默认开发。
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
  timeout: DEFAULT_REQUEST_TIMEOUT_MS,
})

// 请求拦截器
request.interceptors.request.use(
  (config) => {
    const token = getAccessToken()
    if (token) {
      config.headers = setHeader(config.headers, 'Authorization', `Bearer ${token}`) as typeof config.headers
    }
    // 每笔请求带单号；后端中间件会原样回传并写入访问日志。
    config.headers = setHeader(config.headers, 'X-Request-ID', createRequestId()) as typeof config.headers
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
  (response) => {
    // return response.data 之前先读头，否则业务侧拿不到 Request ID。
    // 成功路径的 debug 只在开发环境打，避免生产控制台刷屏；错误仍始终 console.error。
    if (import.meta.env.DEV) {
      const requestId = response.headers?.['x-request-id']
      if (requestId) {
        console.debug('[api]', response.config.method, response.config.url, 'request_id=', requestId)
      }
    }
    return response.data
  },
  (error) => {
    const requestId = error.response?.headers?.['x-request-id']
    console.error('API Error', { requestId, error })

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
