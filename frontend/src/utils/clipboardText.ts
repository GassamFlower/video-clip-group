/** 将文本写入剪贴板；失败时返回 false（如无权限、浏览器策略限制等）。内网 HTTP 无 Secure Context 时 Clipboard API 常不可用，会回退到 execCommand。 */
export async function copyTextToClipboard(text: string): Promise<boolean> {
  const s = (text ?? '').toString()
  if (!s) return false

  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      if (typeof window !== 'undefined' && window.isSecureContext) {
        await navigator.clipboard.writeText(s)
        return true
      }
    } catch {
      /* fall through */
    }
  }
  if (typeof document === 'undefined') return false
  try {
    const prev = document.activeElement as HTMLElement | null
    const ta = document.createElement('textarea')
    ta.value = s
    ta.readOnly = true
    ta.setAttribute('readonly', '')
    ta.style.position = 'fixed'
    ta.style.left = '-9999px'
    ta.style.top = '0'
    ta.style.width = '1px'
    ta.style.height = '1px'
    ta.style.padding = '0'
    ta.style.border = '0'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.focus()
    ta.select()
    ta.setSelectionRange(0, s.length)
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    prev?.focus?.()
    return ok
  } catch {
    return false
  }
}
