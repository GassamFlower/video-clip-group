import { createRouter, createWebHistory } from 'vue-router'
import { isLoggedIn } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录', guest: true },
  },
  {
    path: '/',
    name: 'TaskList',
    component: () => import('@/views/TaskList.vue'),
    meta: { title: '任务', requiresAuth: true },
  },
  {
    path: '/settings',
    name: 'Settings',
    component: () => import('@/views/Settings.vue'),
    meta: { title: '设置', requiresAuth: true },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

const SITE = 'VideoClipGroup'

router.beforeEach((to, _from, next) => {
  // 需要登录但未登录 → 跳转登录页
  if (to.meta.requiresAuth && !isLoggedIn()) {
    next({ name: 'Login', query: { redirect: to.fullPath } })
  }
  // 已登录用户访问登录页 → 跳转首页
  else if (to.meta.guest && isLoggedIn()) {
    next({ name: 'TaskList' })
  }
  else {
    next()
  }
})

router.afterEach((to) => {
  const piece = to.meta.title as string | undefined
  document.title = piece ? `${piece} · ${SITE}` : SITE
})

export default router
