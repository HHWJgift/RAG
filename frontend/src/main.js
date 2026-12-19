import { createApp } from 'vue'
import AppRoot from './AppRoot.vue'
import router from './router'
import { registerUnauthorizedHandler } from './api/knowledge'
import { authStore } from './composables/useAuth'

// 会话过期（401）时清掉登录态并跳回登录页，带上原目标地址
registerUnauthorizedHandler(() => {
  authStore.clearUser()
  const current = router.currentRoute.value
  if (current?.name !== 'login') {
    router.push({ path: '/login', query: { redirect: current?.fullPath || '/' } })
  }
})

createApp(AppRoot).use(router).mount('#app')
