/**
 * 生产环境若误将 VITE_API_BASE / VITE_WS_URL 写成 127.0.0.1 或 localhost，
 * 其它电脑用「服务器 IP / 主机名」打开页面时，请求会错误地打到用户本机。
 * 此时强制改为与当前页同源的相对路径，保证每台电脑的上传、预览都走部署机。
 */

/** 当前页是否从本机回环打开。为 false 时表示常用浏览器地址为局域网 IP/域名，「在服务器上打开资源管理器」与访问者本机不是同一台。 */
export function browserHostIsLoopback(): boolean {
  if (typeof window === 'undefined') return true
  const h = window.location.hostname
  return h === 'localhost' || h === '127.0.0.1' || h === '[::1]'
}

function envPointsToLoopback(url: string): boolean {
  const s = url.trim().toLowerCase()
  return (
    s.includes('127.0.0.1') ||
    s.includes('localhost') ||
    s.includes('[::1]') ||
    s.includes('0.0.0.0')
  )
}

/** 与 axios、静态资源预览共用的 API 根路径（无尾部斜杠），如 `/api` 或完整 URL */
export function resolveApiBase(): string {
  const raw = (import.meta.env.VITE_API_BASE as string | undefined)?.trim()
  if (!raw) return '/api'
  if (typeof window !== 'undefined' && envPointsToLoopback(raw) && !browserHostIsLoopback()) {
    return '/api'
  }
  return raw.replace(/\/+$/, '')
}

/** 当前页下的绝对 API 地址，如 http://192.168.1.5:3000/api/files/upload（供 XHR/fetch 绕过 axios 头处理） */
export function buildApiUrl(absolutePath: string): string {
  const prefix = resolveApiBase().replace(/\/+$/, '') || '/api'
  const path = absolutePath.startsWith('/') ? absolutePath : `/${absolutePath}`
  if (prefix.startsWith('http://') || prefix.startsWith('https://')) {
    return `${prefix}${path}`
  }
  if (typeof window === 'undefined') {
    return `${prefix}${path}`
  }
  return `${window.location.origin}${prefix}${path}`
}

/** WebSocket 完整 URL；未配置时返回 null，由调用方用 location 拼接 */
export function resolveWsOverrideUrl(): string | null {
  const raw = (import.meta.env.VITE_WS_URL as string | undefined)?.trim()
  if (!raw) return null
  if (typeof window !== 'undefined' && envPointsToLoopback(raw) && !browserHostIsLoopback()) {
    return null
  }
  return raw
}
