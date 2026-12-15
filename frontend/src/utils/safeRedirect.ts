/**
 * 登录/注册成功后的回跳地址校验。
 * 只允许站内相对路径，并排除认证页本身，避免跳回登录页空转。
 */
export function resolveSafeRedirect(rawRedirect: unknown, fallback = '/chat'): string {
  if (
    typeof rawRedirect === 'string' &&
    rawRedirect.startsWith('/') &&
    !rawRedirect.startsWith('//') &&
    rawRedirect !== '/login' &&
    rawRedirect !== '/register' &&
    !rawRedirect.startsWith('/login?') &&
    !rawRedirect.startsWith('/register?')
  ) {
    return rawRedirect
  }
  return fallback
}
