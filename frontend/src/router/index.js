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
      meta: { requiresAuth: true, requiresAdmin: true }
    },
    {
      path: '/admin/documents',
      name: 'admin-documents',
      component: () => import('../views/DocumentsAdminView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true }
    },
    {
      path: '/admin/retrieval',
      name: 'admin-retrieval',
      component: () => import('../views/RetrievalDebugView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true }
    },
    {
      path: '/admin/users',
      name: 'admin-users',
      component: () => import('../views/UsersAdminView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true }
    },
    {
      path: '/admin/graph',
      name: 'admin-graph',
      component: () => import('../views/GraphView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true }
    },
    {
      path: '/admin/sources',
      name: 'admin-sources',
      component: () => import('../views/SourcesAdminView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true }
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

  // 后台路由仅管理员可进，普通用户直接访问会被拦回问答页
  if (to.meta?.requiresAdmin && !authStore.isAdmin.value) {
    return { path: '/' }
  }

  return true
}

router.beforeEach(authGuard)

export default router
