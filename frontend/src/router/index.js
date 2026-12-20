import { createRouter, createWebHistory } from 'vue-router'
import { authStore } from '../composables/useAuth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'workspace',
      component: () => import('../App.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
      meta: { public: true }
    },
    {
      path: '/admin/audits',
      name: 'audits',
      component: () => import('../views/AuditView.vue'),
      meta: { requiresAuth: true }
    },
    { path: '/:pathMatch(.*)*', redirect: '/' }
  ]
})

/** 全局登录守卫：先等首次会话检查完成，再决定是否放行 */
export async function authGuard(to) {
  await authStore.ensureInitialized()

  if (to.meta?.public) {
    return authStore.isLoggedIn.value ? { path: '/' } : true
  }

  if (to.meta?.requiresAuth && !authStore.isLoggedIn.value) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  return true
}

router.beforeEach(authGuard)

export default router
