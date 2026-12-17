import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { authMock, routerMock } = vi.hoisted(() => ({
  authMock: {
    login: vi.fn(),
    loading: null,
    error: null
  },
  routerMock: {
    push: vi.fn(),
    query: {}
  }
}))

vi.mock('../../composables/useAuth', async () => {
  const { ref } = await import('vue')
  authMock.loading = ref(false)
  authMock.error = ref('')
  return {
    useAuth: () => ({
      login: authMock.login,
      loading: authMock.loading,
      error: authMock.error
    })
  }
})

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: routerMock.push }),
  useRoute: () => ({ query: routerMock.query })
}))

if (typeof globalThis.localStorage === 'undefined') {
  const memory = new Map()
  globalThis.localStorage = {
    getItem: (key) => (memory.has(key) ? memory.get(key) : null),
    setItem: (key, value) => memory.set(key, String(value)),
    removeItem: (key) => memory.delete(key),
    clear: () => memory.clear()
  }
}

import LoginView from '../LoginView.vue'

describe('LoginView 登录页', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    authMock.loading.value = false
    authMock.error.value = ''
    routerMock.query = {}
    localStorage.clear()
  })

  it('渲染用户名、密码输入框和登录按钮', () => {
    const wrapper = mount(LoginView)
    expect(wrapper.find('input[type="text"]').exists()).toBe(true)
    expect(wrapper.find('input[type="password"]').exists()).toBe(true)
    expect(wrapper.find('button.login-btn').text()).toContain('登录')
  })

  it('登录中禁用按钮并显示登录中文案', async () => {
    authMock.loading.value = true
    const wrapper = mount(LoginView)
    await wrapper.vm.$nextTick()
    expect(wrapper.find('button.login-btn').attributes('disabled')).toBeDefined()
    expect(wrapper.find('button.login-btn').text()).toContain('登录中')
  })

  it('显示 useAuth 返回的登录错误', () => {
    authMock.error.value = '密码错误'
    const wrapper = mount(LoginView)
    expect(wrapper.text()).toContain('密码错误')
  })

  it('登录成功后跳转到 redirect 指定地址', async () => {
    routerMock.query.redirect = '/documents'
    authMock.login.mockResolvedValue(true)
    const wrapper = mount(LoginView)

    await wrapper.find('input[type="text"]').setValue('alice')
    await wrapper.find('input[type="password"]').setValue('pwd')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(authMock.login).toHaveBeenCalledWith({ username: 'alice', password: 'pwd' })
    expect(routerMock.push).toHaveBeenCalledWith('/documents')
  })

  it('用户名为空时不提交登录', async () => {
    const wrapper = mount(LoginView)
    await wrapper.find('form').trigger('submit')
    expect(authMock.login).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请输入用户名和密码')
  })
})
