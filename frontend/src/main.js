import { createApp } from 'vue'
import AppRoot from './AppRoot.vue'
import router from './router'
import { registerForbiddenHandler, registerUnauthorizedHandler } from './api/knowledge'
import { authStore } from './composables/useAuth'

// 会话过期（401）时清掉登录态并跳回登录页，带上原目标地址
registerUnauthorizedHandler(() => {
  authStore.clearUser()
  const current = router.currentRoute.value
  if (current?.name !== 'login') {
    router.push({ path: '/login', query: { redirect: current?.fullPath || '/' } })
  }
})

// 403 兜底：仅当被拒原因是「需要管理员权限」时刷新身份并拦回问答页；
// 其他业务性 403（如不能修改自己）交给页面自身展示错误，避免误踢
registerForbiddenHandler((error) => {
  const detail = error?.response?.data?.detail || ''
  if (typeof detail !== 'string' || !detail.includes('管理员')) return
  const current = router.currentRoute.value
  authStore.checkSession()
  if (current?.path?.startsWith('/admin')) {
    router.push({ path: '/' })
  }
})

createApp(AppRoot).use(router).mount('#app')
