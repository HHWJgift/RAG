import { ref, computed } from 'vue'
import { api, mock, USE_MOCK } from '../api/knowledge'

const MOCK_SESSION_KEY = 'rag-ui-mock-session'

const user = ref(null)
const checking = ref(true)
const loading = ref(false)
const error = ref('')
let initPromise = null

const isLoggedIn = computed(() => !!user.value)
const isAdmin = computed(() => user.value?.role === 'admin')

function readMockSession() {
  try {
    return sessionStorage.getItem(MOCK_SESSION_KEY) === '1'
  } catch {
    return false
  }
}

function writeMockSession(active) {
  try {
    if (active) sessionStorage.setItem(MOCK_SESSION_KEY, '1')
    else sessionStorage.removeItem(MOCK_SESSION_KEY)
  } catch {
    // 隐私模式等场景下 sessionStorage 不可用时静默忽略
  }
}

function setUser(value) {
  user.value = value || null
}

function clearUser() {
  user.value = null
  writeMockSession(false)
}

function normalizeUser(data) {
  if (!data) return null
  const raw = data.user || data
  const departmentId = raw.department_id ?? raw.departmentId ?? null
  return {
    id: raw.id ?? raw.userId ?? null,
    username: raw.username ?? raw.userName ?? raw.name ?? '',
    department_id: departmentId,
    department:
      raw.department ?? raw.dept ?? raw.departmentName ?? raw.department_name ??
      (departmentId != null ? String(departmentId) : ''),
    // 仅在后端返回角色时带上，兼容未返回 role 的旧接口与现有测试
    ...(raw.role != null ? { role: raw.role } : {})
  }
}

function extractError(err) {
  const data = err?.response?.data
  if (typeof data === 'string') return data
  return data?.detail || data?.message || err?.message || ''
}

async function checkSession() {
  error.value = ''
  try {
    if (USE_MOCK) {
      setUser(readMockSession() ? normalizeUser(await mock.getCurrentUser()) : null)
    } else {
      setUser(normalizeUser(await api.getCurrentUser()))
    }
  } catch {
    clearUser()
  } finally {
    checking.value = false
  }
  return user.value
}

function ensureInitialized() {
  if (!initPromise) initPromise = checkSession()
  return initPromise
}

async function login(payload) {
  loading.value = true
  error.value = ''
  try {
    if (USE_MOCK) {
      setUser(normalizeUser(await mock.login(payload)))
      writeMockSession(true)
      return true
    }

    setUser(normalizeUser(await api.login(payload)))
    if (!user.value) await checkSession()
    return true
  } catch (err) {
    error.value = extractError(err) || '登录失败，请检查用户名和密码'
    clearUser()
    return false
  } finally {
    loading.value = false
  }
}

async function logout() {
  loading.value = true
  error.value = ''
  try {
    if (!USE_MOCK) await api.logout()
    else await mock.logout()
  } catch {
    // 退出接口失败时也要清掉前端登录态
  } finally {
    clearUser()
    loading.value = false
  }
}

/** 仅供测试重置单例状态 */
function resetAuthState() {
  user.value = null
  checking.value = true
  loading.value = false
  error.value = ''
  initPromise = null
  writeMockSession(false)
}

export const authStore = {
  user,
  isLoggedIn,
  isAdmin,
  checking,
  loading,
  error,
  login,
  logout,
  checkSession,
  ensureInitialized,
  clearUser,
  resetAuthState
}

/** 组件和路由守卫都通过它拿到同一份登录状态 */
export function useAuth() {
  return authStore
}
