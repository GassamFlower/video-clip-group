import { reactive } from 'vue'

export interface UserInfo {
  id: number
  email: string
  nickname: string
}

export interface AuthState {
  token: string | null
  user: UserInfo | null
}

// 从 localStorage 恢复登录态
function loadAuth(): AuthState {
  try {
    const saved = localStorage.getItem('vcg_auth')
    if (saved) {
      const parsed = JSON.parse(saved)
      if (parsed.token && parsed.user) return parsed
    }
  } catch { /* ignore */ }
  return { token: null, user: null }
}

export const auth = reactive<AuthState>(loadAuth())

export function saveAuth(token: string, user: UserInfo) {
  auth.token = token
  auth.user = user
  localStorage.setItem('vcg_auth', JSON.stringify({ token, user }))
}

export function clearAuth() {
  auth.token = null
  auth.user = null
  localStorage.removeItem('vcg_auth')
}

export function isLoggedIn(): boolean {
  return !!auth.token && !!auth.user
}

/** 获取 auth header（用于 axios 请求拦截器） */
export function authHeader(): Record<string, string> {
  return auth.token ? { Authorization: `Bearer ${auth.token}` } : {}
}
