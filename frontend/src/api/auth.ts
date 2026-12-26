import request from "@/utils/request";

export interface RegisterPayload {
  username: string;
  email: string;
  password: string;
}

export interface LoginPayload {
  username: string;
  password: string;
}

export interface UserInfo {
  id: number;
  username: string;
  email: string;
  // 与后端 UserResponse 字段名保持一致（snake_case）。
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

// 注册
export function register(payload: RegisterPayload) {
  return request.post<UserInfo, UserInfo>('/auth/register', payload)
}

// 登录
export function login(payload: LoginPayload) {
  return request.post<TokenResponse, TokenResponse>('/auth/login', payload)
}

// 获取当前用户信息
export function getMe() {
  return request.get<UserInfo, UserInfo>('/auth/me')
}