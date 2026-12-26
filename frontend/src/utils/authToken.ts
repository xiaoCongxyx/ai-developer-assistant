const TOKEN_KEY = "ada_access_token";

// 获取 access token
export function getAccessToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

// 设置 access token
export function setAccessToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token)
}

// 清除 access token
export function clearAccessToken() {
  localStorage.removeItem(TOKEN_KEY)
}