import axios from 'axios'

// API 前缀：来自环境变量，默认 /api（与 vite 代理配置保持一致）
const API_BASE = import.meta.env.VITE_API_BASE || '/api'

// 登录相关接口路径集中在这里，后端确定后只改这三行
export const AUTH_ENDPOINTS = {
  login: '/auth/login',
  logout: '/auth/logout',
  me: '/auth/me'
}

// 统一的 axios 实例，withCredentials 让请求自动携带 HttpOnly Cookie
const http = axios.create({
  baseURL: API_BASE,
  timeout: 15000,
  withCredentials: true,
})

// 响应拦截：把后端返回的数据直接取出，错误统一抛出
http.interceptors.response.use(
  (response) => response.data,
  (error) => Promise.reject(error)
)

/** 是否使用模拟数据（默认 true，无需后端即可运行） */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

// ========== 真实接口（后端接入时启用，USE_MOCK=false） ==========

export const api = {
  login: (payload) => http.post(AUTH_ENDPOINTS.login, payload),
  logout: () => http.post(AUTH_ENDPOINTS.logout),
  getCurrentUser: () => http.get(AUTH_ENDPOINTS.me),
  getDocuments: () => http.get('/documents'),
  uploadDocument: (formData) => http.post('/documents/upload', formData),
  deleteDocument: (id) => http.delete(`/documents/${id}`),
  askQuestion: (question) => http.post('/chat/ask', { question }),
  checkHealth: () => http.get('/health'),
}

// ========== 模拟数据（默认路径，效果与原来一致） ==========

let mockIdSeed = Date.now()
const nextMockId = () => ++mockIdSeed

export const mock = {
  getDocuments: async () => [
    {
      id: 1,
      name: '员工手册.pdf',
      previewText:
        '员工手册：\n\n1. 报销需要填写申请单；\n2. 票据需要部门负责人审批；\n3. 审批完成后交由财务复核；\n4. 财务复核通过后执行打款。\n\n入职须知：\n- 工作时间为周一至周五 9:00 - 18:00；\n- 请假需提前在系统提交申请。'
    },
    {
      id: 2,
      name: '项目规范.pdf',
      previewText:
        '项目规范：\n\n1. 需求阶段：提交需求文档并评审；\n2. 开发阶段：按模块分工提交代码；\n3. 测试阶段：提测前完成自测；\n4. 上线阶段：评审通过后统一发布。'
    }
  ],

  askQuestion: async () => {
    await new Promise((resolve) => setTimeout(resolve, 1400))
    return {
      answer:
        '报销流程：员工填写申请单，附上票据，部门负责人审批，转交财务复核，复核完成执行打款。',
      sources: ['员工手册.pdf', '财务规范.md'],
    }
  },

  nextId: nextMockId,
}

export default http
