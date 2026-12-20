import axios from 'axios'

// API 前缀：来自环境变量，默认 /api（与 vite 代理配置保持一致）
const API_BASE = import.meta.env.VITE_API_BASE || '/api'

// 登录相关接口路径集中在这里，与接口约定表保持一致
export const AUTH_ENDPOINTS = {
  login: '/login',
  logout: '/logout',
  me: '/me'
}

// 统一的 axios 实例，withCredentials 让请求自动携带 HttpOnly Cookie
const http = axios.create({
  baseURL: API_BASE,
  timeout: 15000,
  withCredentials: true,
})

// 401 统一处理：由应用入口注册，避免 api 层与路由互相依赖
let unauthorizedHandler = null
export function registerUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null
}

// 响应拦截：把后端返回的数据直接取出，错误统一抛出
http.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error?.response?.status === 401 && unauthorizedHandler) unauthorizedHandler()
    return Promise.reject(error)
  }
)

/** 是否使用模拟数据（默认 true，无需后端即可运行） */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

/** 统一提取后端 detail，供各模块展示 */
export function getErrorMessage(err, fallback = '请求失败') {
  const data = err?.response?.data
  if (typeof data === 'string') return data
  return data?.detail || data?.message || err?.message || fallback
}

// ========== 真实接口（后端接入时启用，USE_MOCK=false） ==========

export const api = {
  login: (payload) => http.post(AUTH_ENDPOINTS.login, payload),
  logout: () => http.post(AUTH_ENDPOINTS.logout),
  getCurrentUser: () => http.get(AUTH_ENDPOINTS.me),
  getDocuments: (params = {}) => http.get('/documents', { params }),
  uploadDocument: (formData) => http.post('/documents', formData),
  deleteDocument: (id) => http.delete(`/documents/${id}`),
  getDocument: (id, download = false) =>
    http.get(`/documents/${id}`, { params: { download }, responseType: 'blob' }),
  // 问答耗时可能达到几十秒，单独放宽超时；其他接口仍用全局 15 秒
  askQuestion: (question, top_k = 5) =>
    http.post('/chat', { question, top_k }, { timeout: 120000 }),
  checkHealth: () => http.get('/health'),
  getAudits: (params) => http.get('/admin/audits', { params }),
  exportAudits: (params) => http.get('/admin/audits/export', { params, responseType: 'blob' }),
  getAuditDetail: (id) => http.get(`/admin/audits/${id}`),
}

// ========== 模拟数据（默认路径，结构与真实接口保持一致） ==========

let mockIdSeed = Date.now()
const nextMockId = () => ++mockIdSeed

const MOCK_USER = { id: 1, username: 'demo', department_id: 1 }

const MOCK_DOCUMENTS = [
  {
    id: 1,
    name: '员工手册.pdf',
    previewText:
      '员工手册：\n\n1. 报销需要填写申请单；\n2. 票据需要部门负责人审批；\n3. 审批完成后交由财务复核；\n4. 财务复核通过后执行打款。\n\n入职须知：\n- 工作时间为周一至周五 9:00 - 18:00；\n- 请假需提前在系统提交申请。',
    size: 2048,
    version: 2,
    is_current: true,
    created_at: '2026-01-01T09:00:00Z'
  },
  {
    id: 2,
    name: '项目规范.pdf',
    previewText:
      '项目规范：\n\n1. 需求阶段：提交需求文档并评审；\n2. 开发阶段：按模块分工提交代码；\n3. 测试阶段：提测前完成自测；\n4. 上线阶段：评审通过后统一发布。',
    size: 1536,
    version: 1,
    is_current: true,
    created_at: '2026-01-02T09:00:00Z'
  },
  {
    id: 3,
    name: '员工手册.pdf',
    previewText: '员工手册（旧版）：报销需要填写申请单。',
    size: 1800,
    version: 1,
    is_current: false,
    created_at: '2025-12-01T09:00:00Z'
  }
]

const MOCK_AUDITS = [
  {
    id: 1,
    username: 'demo',
    department_id: 1,
    question: '报销流程是什么？',
    answer: '员工填写申请单，部门负责人审批后交财务复核。',
    created_at: '2026-01-03T10:00:00Z'
  },
  {
    id: 2,
    username: 'alice',
    department_id: 2,
    question: '请假需要提前多久申请？',
    answer: '请假需提前在系统提交申请。',
    created_at: '2026-01-04T11:30:00Z'
  }
]

export const mock = {
  login: async (payload) => {
    const username = String(payload?.username || '').trim()
    const password = String(payload?.password || '')
    if (!username || !password) throw new Error('请输入用户名和密码')
    return { message: '登录成功', user: { ...MOCK_USER, username } }
  },

  logout: async () => ({ message: '已退出' }),

  getCurrentUser: async () => ({ ...MOCK_USER }),

  checkHealth: async () => ({ status: 'ok' }),

  getDocuments: async (params = {}) => {
    const docs = params.show_all
      ? MOCK_DOCUMENTS
      : MOCK_DOCUMENTS.filter((doc) => doc.is_current !== false)
    return docs.map((doc) => ({ ...doc }))
  },

  uploadDocument: async (files) =>
    Array.from(files || []).map((file) => {
      const document_id = nextMockId()
      return {
        filename: file.name || `document-${document_id}.txt`,
        status: 'ok',
        document_id,
        chunks: 1
      }
    }),

  deleteDocument: async (id) => ({ deleted: id, files: [] }),

  getDocument: async (id) => {
    const doc = MOCK_DOCUMENTS.find((item) => String(item.id) === String(id))
    return new Blob([doc?.previewText || '模拟文档内容'], {
      type: 'text/plain;charset=utf-8'
    })
  },

  askQuestion: async () => {
    await new Promise((resolve) => setTimeout(resolve, 1400))
    return {
      answer:
        '报销流程：员工填写申请单，附上票据[1]，部门负责人审批，转交财务复核[2]，复核完成执行打款。',
      sources: [
        {
          name: '员工手册.pdf',
          filename: '员工手册.pdf',
          document_id: 1,
          chunk_index: 0,
          chapter: '第 2 章 费用报销',
          page: 5,
          score: 0.92,
          text: '报销需要填写申请单，票据需要部门负责人审批。'
        },
        {
          name: '财务规范.md',
          filename: '财务规范.md',
          document_id: 3,
          chunk_index: 2,
          chapter: '',
          page: 0,
          score: 0.86,
          text: '审批完成后交由财务复核，复核通过后执行打款。'
        }
      ]
    }
  },

  getAudits: async (params = {}) => {
    const { username = '', department_id = '', page = 1, page_size = 20 } = params
    const keyword = String(username).trim().toLowerCase()
    const filtered = MOCK_AUDITS.filter((item) => {
      const matchUser = !keyword || item.username.toLowerCase().includes(keyword)
      const matchDept =
        department_id === '' || String(item.department_id) === String(department_id)
      return matchUser && matchDept
    })
    const start = (Number(page) - 1) * Number(page_size)
    return {
      total: filtered.length,
      page: Number(page),
      page_size: Number(page_size),
      items: filtered.slice(start, start + Number(page_size))
    }
  },

  exportAudits: async () => {
    const header = 'id,username,department_id,question,answer,created_at\n'
    const rows = MOCK_AUDITS.map((item) =>
      [item.id, item.username, item.department_id, item.question, item.answer, item.created_at]
        .map((value) => `"${String(value).replace(/"/g, '""')}"`)
        .join(',')
    )
    return new Blob([header + rows.join('\n')], { type: 'text/csv;charset=utf-8' })
  },

  getAuditDetail: async (id) => {
    const found = MOCK_AUDITS.find((item) => String(item.id) === String(id))
    return found ? { ...found } : { ...MOCK_AUDITS[0], id: Number(id) }
  },

  nextId: nextMockId,
}

export default http
