import { beforeEach, describe, expect, it, vi } from 'vitest'

const { apiMock, mockMock, mockState } = vi.hoisted(() => ({
  apiMock: {
    login: vi.fn(),
    logout: vi.fn(),
    getCurrentUser: vi.fn()
  },
  mockMock: {
    login: vi.fn(async (payload) => {
      const username = String(payload?.username || '').trim()
      const password = String(payload?.password || '')
      if (!username || !password) throw new Error('请输入用户名和密码')
      return { message: '登录成功', user: { id: 1, username, department_id: 1 } }
    }),
    logout: vi.fn(async () => ({ message: '已退出' })),
    getCurrentUser: vi.fn(async () => ({ id: 1, username: 'demo', department_id: 1 }))
  },
  mockState: { useMock: true }
}))

vi.mock('../../api/knowledge', () => ({
  get USE_MOCK() {
    return mockState.useMock
  },
  api: apiMock,
  mock: mockMock,
  default: {}
}))

if (typeof globalThis.sessionStorage === 'undefined') {
  const memory = new Map()
  globalThis.sessionStorage = {
    getItem: (key) => (memory.has(key) ? memory.get(key) : null),
    setItem: (key, value) => memory.set(key, String(value)),
    removeItem: (key) => memory.delete(key),
    clear: () => memory.clear()
  }
}

import { authGuard } from '../../router'
import { authStore, useAuth } from '../useAuth'

describe('useAuth 登录状态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockState.useMock = true
    sessionStorage.clear()
    authStore.resetAuthState()
  })

  it('useAuth 返回同一个单例', () => {
    expect(useAuth()).toBe(authStore)
  })

  it('mock 登录成功写入用户和演示会话', async () => {
    const ok = await authStore.login({ username: 'alice', password: '123456' })
    expect(ok).toBe(true)
    expect(authStore.user.value).toEqual({
      id: 1,
      username: 'alice',
      department_id: 1,
      department: '1'
    })
    expect(authStore.isLoggedIn.value).toBe(true)
    expect(sessionStorage.getItem('rag-ui-mock-session')).toBe('1')
  })

  it('mock 登录缺少密码时给出提示', async () => {
    const ok = await authStore.login({ username: 'alice', password: '' })
    expect(ok).toBe(false)
    expect(authStore.error.value).toBe('请输入用户名和密码')
    expect(authStore.user.value).toBeNull()
  })

  it('退出登录清空用户和演示会话', async () => {
    await authStore.login({ username: 'alice', password: '123456' })
    await authStore.logout()
    expect(authStore.user.value).toBeNull()
    expect(sessionStorage.getItem('rag-ui-mock-session')).toBeNull()
  })

  it('首次初始化会恢复 mock 演示会话', async () => {
    sessionStorage.setItem('rag-ui-mock-session', '1')
    await authStore.ensureInitialized()
    expect(authStore.user.value.username).toBe('demo')
    expect(authStore.user.value.department_id).toBe(1)
    expect(authStore.checking.value).toBe(false)
  })

  it('真实模式 checkSession 遇到 401 会清空用户', async () => {
    mockState.useMock = false
    authStore.user.value = { username: 'stale' }
    apiMock.getCurrentUser.mockRejectedValueOnce({ response: { status: 401 } })
    await authStore.checkSession()
    expect(authStore.user.value).toBeNull()
    expect(authStore.checking.value).toBe(false)
  })

  it('真实模式登录会归一化 department_id 字段', async () => {
    mockState.useMock = false
    apiMock.login.mockResolvedValueOnce({ id: 9, userName: 'bob', department_id: 2 })
    const ok = await authStore.login({ username: 'bob', password: 'x' })
    expect(ok).toBe(true)
    expect(authStore.user.value).toEqual({
      id: 9,
      username: 'bob',
      department_id: 2,
      department: '2'
    })
  })

  it('真实模式登录会识别 department_name 和 role 字段', async () => {
    mockState.useMock = false
    apiMock.login.mockResolvedValueOnce({
      message: '登录成功',
      user: { id: 1, username: 'A_user', department_id: 1, department_name: 'A部门', role: 'admin' }
    })
    const ok = await authStore.login({ username: 'A_user', password: 'x' })
    expect(ok).toBe(true)
    expect(authStore.user.value).toEqual({
      id: 1,
      username: 'A_user',
      department_id: 1,
      department: 'A部门',
      role: 'admin'
    })
    expect(authStore.isAdmin.value).toBe(true)
  })

  it('真实模式会话检查会识别 department_name 和 role 字段', async () => {
    mockState.useMock = false
    apiMock.getCurrentUser.mockResolvedValueOnce({
      id: 1, username: 'A_user', department_id: 1, department_name: 'A部门', role: 'admin'
    })
    await authStore.checkSession()
    expect(authStore.user.value).toEqual({
      id: 1,
      username: 'A_user',
      department_id: 1,
      department: 'A部门',
      role: 'admin'
    })
    expect(authStore.isAdmin.value).toBe(true)
  })

  it('真实模式登录失败会保存错误提示', async () => {
    mockState.useMock = false
    apiMock.login.mockRejectedValueOnce({ response: { data: { detail: '密码错误' } } })
    const ok = await authStore.login({ username: 'bob', password: 'wrong' })
    expect(ok).toBe(false)
    expect(authStore.error.value).toBe('密码错误')
  })

  it('真实模式退出接口失败也会清空前端登录态', async () => {
    mockState.useMock = false
    authStore.user.value = { username: 'bob' }
    apiMock.logout.mockRejectedValueOnce(new Error('network'))
    await authStore.logout()
    expect(apiMock.logout).toHaveBeenCalled()
    expect(authStore.user.value).toBeNull()
  })
})

describe('authGuard 登录守卫', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockState.useMock = true
    sessionStorage.clear()
    authStore.resetAuthState()
  })

  it('未登录访问需要登录的页面会带 redirect 跳登录页', async () => {
    const result = await authGuard({ path: '/', fullPath: '/', meta: { requiresAuth: true } })
    expect(result).toEqual({ path: '/login', query: { redirect: '/' } })
  })

  it('已登录访问登录页会跳回问答页', async () => {
    await authStore.login({ username: 'carol', password: 'x' })
    const result = await authGuard({ path: '/login', fullPath: '/login', meta: { public: true } })
    expect(result).toEqual({ path: '/' })
  })

  it('已登录访问问答页会放行', async () => {
    await authStore.login({ username: 'carol', password: 'x' })
    const result = await authGuard({ path: '/', fullPath: '/', meta: { requiresAuth: true } })
    expect(result).toBe(true)
  })
})
