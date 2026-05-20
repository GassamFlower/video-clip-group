import { ref } from 'vue'

const LS_KEY = 'vcg_workspace'

function readFromStorage(): string {
  try {
    const s = (localStorage.getItem(LS_KEY) || 'default').trim()
    return s || 'default'
  } catch {
    return 'default'
  }
}

/** 与 localStorage 同步；切换后请 watch 此 ref 并刷新任务/素材等数据 */
export const workspaceSlugRef = ref(readFromStorage())

export function getWorkspaceSlug(): string {
  return workspaceSlugRef.value
}

export function setWorkspaceSlug(slug: string): void {
  const s = (slug || 'default').trim() || 'default'
  workspaceSlugRef.value = s
  try {
    localStorage.setItem(LS_KEY, s)
  } catch {
    /* ignore */
  }
}
