<template>
  <el-config-provider>
    <div class="app-shell">
      <header class="app-header">
        <RouterLink to="/" class="brand-block">
          <span class="brand-mark" aria-hidden="true" />
          <span class="brand-text">
            <span class="brand-name">VideoClipGroup</span>
            <span class="brand-tagline">批量字幕 · 贴片 · 成片</span>
          </span>
        </RouterLink>
        <div class="workspace-bar">
          <span class="ws-label">工作区</span>
          <el-select
            v-model="currentWs"
            size="small"
            class="ws-select"
            filterable
            placeholder="选择工作区"
            @change="onWorkspaceChange"
          >
            <el-option
              v-for="w in wsList"
              :key="w.slug"
              :label="w.name ? `${w.name} (${w.slug})` : w.slug"
              :value="w.slug"
            />
          </el-select>
          <el-button size="small" plain @click="openCreateWs">新建</el-button>
          <el-button
            size="small"
            type="danger"
            plain
            :disabled="!deletableWorkspaces.length"
            @click="openDeleteWsDialog"
          >
            删除
          </el-button>
        </div>
        <el-menu
          mode="horizontal"
          :ellipsis="false"
          router
          class="top-menu"
          :default-active="route.path"
        >
          <el-menu-item index="/">
            <el-icon class="nav-ico"><List /></el-icon>
            <span>任务</span>
          </el-menu-item>
          <el-menu-item index="/settings">
            <el-icon class="nav-ico"><Setting /></el-icon>
            <span>设置</span>
          </el-menu-item>
        </el-menu>
        <div class="user-bar">
          <template v-if="auth.user">
            <el-dropdown trigger="click" @command="handleUserCommand">
              <span class="user-trigger">
                <el-icon><User /></el-icon>
                <span class="user-name">{{ auth.user.nickname || auth.user.email }}</span>
                <el-icon><ArrowDown /></el-icon>
              </span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="profile" disabled>
                    {{ auth.user.email }}
                  </el-dropdown-item>
                  <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
        </div>
      </header>
      <main class="app-main">
        <RouterView v-slot="{ Component }">
          <transition name="vcg-fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </RouterView>
      </main>
    </div>
    <el-dialog
      v-model="createWsOpen"
      title="新建工作区"
      width="460px"
      destroy-on-close
      class="ws-dialog"
      @closed="resetCreateWs"
    >
      <el-alert type="info" :closable="false" show-icon class="ws-create-alert">
        <template #title>说明</template>
        每个工作区有独立任务表、素材与输出目录。创建后会<strong>自动切换</strong>到新工作区并刷新页面。
      </el-alert>
      <p class="ws-hint ws-hint-tight">
        目录将建在服务器
        <code>workspaces/&lt;slug&gt;/</code>
        下；slug 创建后<strong>不可改名</strong>，请谨慎填写。
      </p>
      <el-form label-position="top" class="ws-form">
        <el-form-item label="显示名称">
          <el-input
            v-model="newWsName"
            maxlength="64"
            show-word-limit
            clearable
            placeholder="如：双十一广告"
            @keyup.enter="submitCreateWs"
          />
        </el-form-item>
        <el-form-item label="slug（目录名）">
          <el-input
            v-model="newWsSlug"
            maxlength="62"
            clearable
            placeholder="如 ads-2025-11"
            @input="onNewWsSlugInput"
            @keyup.enter="submitCreateWs"
          />
          <p class="ws-slug-hint">仅小写字母、数字、连字符与下划线；首尾须为字母或数字；长度 2～62。</p>
          <p v-if="newWsSlugPreview" class="ws-slug-preview">预览路径：<code>{{ newWsSlugPreview }}</code></p>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createWsOpen = false">取消</el-button>
        <el-button type="primary" :loading="createWsLoading" @click="submitCreateWs">创建并切换</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="deleteWsOpen"
      title="删除工作区"
      width="460px"
      destroy-on-close
      class="ws-dialog"
      @closed="onDeleteDialogClosed"
    >
      <el-alert type="warning" :closable="false" show-icon class="ws-delete-alert">
        <template #title>危险操作</template>
        将从注册表移除所选工作区，并<strong>永久删除</strong>目录
        <code>workspaces/&lt;slug&gt;/</code>
        （任务表、素材、成片等）。服务端会写入
        <code>config/workspace_deletions.log</code>，<strong>不可恢复</strong>。
      </el-alert>
      <el-form label-position="top" class="ws-form">
        <el-form-item label="要删除的工作区">
          <el-select v-model="deleteWsSlug" class="ws-select-full" placeholder="请选择">
            <el-option
              v-for="w in deletableWorkspaces"
              :key="w.slug"
              :label="w.name ? `${w.name} (${w.slug})` : w.slug"
              :value="w.slug"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="删除口令" required>
          <el-input
            v-model="deleteWsPassword"
            type="password"
            show-password
            maxlength="128"
            clearable
            placeholder="请输入删除口令"
            autocomplete="off"
            @keyup.enter="submitDeleteWs"
          />
          <p class="ws-slug-hint">须与服务器约定口令一致（默认由运维配置，未改则为 admin123）。</p>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="deleteWsOpen = false">取消</el-button>
        <el-button
          type="danger"
          :loading="deleteWsLoading"
          :disabled="!deleteWsSlug || !deleteWsPassword.trim()"
          @click="submitDeleteWs"
        >
          确认删除
        </el-button>
      </template>
    </el-dialog>
  </el-config-provider>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { List, Setting, User, ArrowDown } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { createWorkspace, deleteWorkspace, fetchWorkspaces, type WorkspaceItem } from '@/api'
import { getWorkspaceSlug, setWorkspaceSlug } from '@/utils/workspace'
import { auth, clearAuth } from '@/stores/auth'
import { useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()
const wsList = ref<WorkspaceItem[]>([])
const currentWs = ref(getWorkspaceSlug())

const createWsOpen = ref(false)
const newWsName = ref('')
const newWsSlug = ref('')
const createWsLoading = ref(false)

const deleteWsOpen = ref(false)
const deleteWsSlug = ref('')
const deleteWsPassword = ref('')
const deleteWsLoading = ref(false)

/** 与后端 validate_new_slug 一致 */
const WS_SLUG_RE = /^[a-z0-9](?:[a-z0-9_-]{0,61}[a-z0-9])?$/

const newWsSlugPreview = computed(() => {
  const s = newWsSlug.value.trim().toLowerCase()
  if (!s) return ''
  return `workspaces/${s}/`
})

const deletableWorkspaces = computed(() => wsList.value.filter((w) => w.slug !== 'default'))

onMounted(async () => {
  try {
    wsList.value = await fetchWorkspaces()
  } catch {
    wsList.value = [{ slug: 'default', name: '默认（主目录）' }]
  }
  const cur = getWorkspaceSlug()
  currentWs.value = cur
  // 必须与服务器 config/workspaces.json 一致；勿把仅存在于本机 localStorage 的 slug 塞进下拉框，
  // 否则 REST 会 400、WebSocket 会在 accept 前 close（uvicorn 记为 403），任务页会一直「正在重新连接」。
  if (!wsList.value.some((w) => w.slug === cur)) {
    setWorkspaceSlug('default')
    currentWs.value = 'default'
    if (cur !== 'default') {
      ElMessage.warning(`工作区「${cur}」在服务器上不存在，已切回默认。请在顶栏「新建」或请运维核对 config/workspaces.json。`)
    }
  }
})

function openCreateWs() {
  resetCreateWs()
  createWsOpen.value = true
}

function resetCreateWs() {
  newWsName.value = ''
  newWsSlug.value = ''
}

function onNewWsSlugInput(val: string) {
  newWsSlug.value = val
    .toLowerCase()
    .replace(/[^a-z0-9_-]/g, '')
    .slice(0, 62)
}

function validateNewSlug(slug: string): string | null {
  if (slug.length < 2) return 'slug 至少 2 个字符'
  if (!WS_SLUG_RE.test(slug)) {
    return 'slug 须以小写字母或数字开头和结尾，只能含小写字母、数字、连字符、下划线，长度 2～62'
  }
  return null
}

function onDeleteDialogClosed() {
  deleteWsSlug.value = ''
  deleteWsPassword.value = ''
}

async function submitCreateWs() {
  const name = newWsName.value.trim()
  const slug = newWsSlug.value.trim().toLowerCase()
  if (!name) {
    ElMessage.warning('请填写显示名称')
    return
  }
  const slugErr = validateNewSlug(slug)
  if (slugErr) {
    ElMessage.warning(slugErr)
    return
  }
  createWsLoading.value = true
  try {
    await createWorkspace({ name, slug })
    setWorkspaceSlug(slug)
    createWsOpen.value = false
    ElMessage.success('已创建，正在切换…')
    location.reload()
  } catch (e: unknown) {
    const msg = e && typeof e === 'object' && 'response' in e ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail : ''
    ElMessage.error(typeof msg === 'string' && msg ? msg : '创建失败')
  } finally {
    createWsLoading.value = false
  }
}

function onWorkspaceChange(slug: string) {
  setWorkspaceSlug(slug)
  currentWs.value = slug
  ElMessage.success('已切换工作区，任务与素材列表将自动刷新')
}

function openDeleteWsDialog() {
  const first = deletableWorkspaces.value[0]?.slug || ''
  const cur = currentWs.value
  deleteWsSlug.value =
    cur !== 'default' && deletableWorkspaces.value.some((w) => w.slug === cur) ? cur : first
  deleteWsOpen.value = true
}

async function submitDeleteWs() {
  const slug = deleteWsSlug.value.trim()
  const pwd = deleteWsPassword.value.trim()
  if (!slug || slug === 'default') return
  if (!pwd) {
    ElMessage.warning('请输入删除口令')
    return
  }
  deleteWsLoading.value = true
  try {
    await deleteWorkspace(slug, pwd)
    ElMessage.success('已删除工作区')
    deleteWsOpen.value = false
    deleteWsPassword.value = ''
    wsList.value = await fetchWorkspaces()
    if (getWorkspaceSlug() === slug) {
      setWorkspaceSlug('default')
      currentWs.value = 'default'
    }
    if (!wsList.value.some((w) => w.slug === getWorkspaceSlug())) {
      setWorkspaceSlug('default')
      currentWs.value = 'default'
    }
  } catch (e: unknown) {
    const ax = e && typeof e === 'object' && 'response' in e ? (e as { response?: { status?: number; data?: { detail?: string } } }).response : undefined
    const detail = ax?.data?.detail
    if (ax?.status === 403) {
      ElMessage.error(typeof detail === 'string' && detail ? detail : '删除口令错误')
    } else {
      ElMessage.error(typeof detail === 'string' && detail ? detail : '删除失败')
    }
  } finally {
    deleteWsLoading.value = false
  }
}

function handleUserCommand(command: string) {
  if (command === 'logout') {
    fetch('/api/auth/logout', { method: 'POST', headers: { Authorization: `Bearer ${auth.token}` } }).catch(() => {})
    clearAuth()
    router.push('/login')
    ElMessage.info('已退出登录')
  }
}
</script>

<style scoped>
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.app-header {
  position: sticky;
  top: 0;
  z-index: 100;
  display: flex;
  align-items: stretch;
  gap: 0.5rem;
  min-height: var(--vcg-header-h);
  padding: 0 1rem 0 1.1rem;
  background: rgba(255, 255, 255, 0.88);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--vcg-border);
  box-shadow: var(--vcg-shadow-sm);
}

.brand-block {
  display: flex;
  align-items: center;
  gap: 0.65rem;
  text-decoration: none;
  color: inherit;
  padding: 0.35rem 0;
  margin-right: 0.25rem;
  border-radius: var(--vcg-radius-sm);
  transition: background 0.15s ease;
}
.brand-block:hover {
  background: rgba(37, 99, 235, 0.06);
}

.brand-mark {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: linear-gradient(135deg, #2563eb 0%, #6366f1 55%, #7c3aed 100%);
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.35);
  flex-shrink: 0;
}

.brand-text {
  display: flex;
  flex-direction: column;
  gap: 0;
  line-height: 1.2;
}

.brand-name {
  font-weight: 700;
  font-size: 1rem;
  letter-spacing: -0.02em;
  color: var(--vcg-text);
}

.brand-tagline {
  font-size: 11px;
  font-weight: 500;
  color: var(--vcg-text-muted);
  margin-top: 2px;
}

.ws-hint {
  font-size: 12px;
  color: var(--vcg-text-muted);
  margin: 0 0 12px;
  line-height: 1.45;
}
.ws-hint code {
  font-size: 11px;
}

.ws-hint-tight {
  margin: 0 0 10px;
}

.ws-create-alert,
.ws-delete-alert {
  margin-bottom: 10px;
}

.ws-create-alert :deep(.el-alert__title),
.ws-delete-alert :deep(.el-alert__title) {
  font-size: 13px;
}

.ws-create-alert :deep(.el-alert__description),
.ws-delete-alert :deep(.el-alert__description) {
  font-size: 12px;
  line-height: 1.45;
}

.ws-form {
  margin-top: 4px;
}

.ws-slug-hint {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.4;
  color: var(--vcg-text-muted);
}

.ws-slug-preview {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--vcg-text-muted);
}

.ws-slug-preview code {
  font-size: 11px;
  color: var(--vcg-text);
}

.workspace-bar {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  margin-left: 0.35rem;
  flex-shrink: 0;
}

.ws-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--vcg-text-muted);
  white-space: nowrap;
}

.ws-select {
  width: 200px;
}

.ws-select-full {
  width: 100%;
}

.top-menu {
  flex: 1;
  justify-content: flex-end;
  border-bottom: none !important;
  --el-menu-bg-color: transparent;
  --el-menu-hover-bg-color: rgba(37, 99, 235, 0.08);
  --el-menu-active-color: var(--el-color-primary);
}

.top-menu :deep(.el-menu-item) {
  border-radius: var(--vcg-radius-sm);
  margin: 10px 0 10px 6px;
  height: 36px;
  line-height: 36px;
  padding: 0 16px !important;
  font-weight: 500;
  border-bottom: none !important;
}

.top-menu :deep(.el-menu-item.is-active) {
  background: rgba(37, 99, 235, 0.1);
  color: var(--el-color-primary);
}

.nav-ico {
  margin-right: 6px;
  vertical-align: middle;
  font-size: 17px;
}

.user-bar {
  display: flex;
  align-items: center;
  margin-left: 8px;
  flex-shrink: 0;
}

.user-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  padding: 4px 10px;
  border-radius: 8px;
  transition: background 0.15s;
  font-size: 13px;
  color: var(--vcg-text);
}

.user-trigger:hover {
  background: rgba(37, 99, 235, 0.08);
}

.user-name {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-main {
  flex: 1;
  padding: 1.15rem 1.25rem 2rem;
  min-height: 0;
  max-width: 1540px;
  margin: 0 auto;
  width: 100%;
  box-sizing: border-box;
}

.vcg-fade-enter-active,
.vcg-fade-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}
.vcg-fade-enter-from,
.vcg-fade-leave-to {
  opacity: 0;
  transform: translateY(4px);
}
</style>
