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

// 401 / 403 统一处理：由应用入口注册，避免 api 层与路由互相依赖
let unauthorizedHandler = null
export function registerUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null
}
let forbiddenHandler = null
export function registerForbiddenHandler(handler) {
  forbiddenHandler = typeof handler === 'function' ? handler : null
}

// 响应拦截：把后端返回的数据直接取出，错误统一抛出
http.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error?.response?.status === 401 && unauthorizedHandler) unauthorizedHandler()
    if (error?.response?.status === 403 && forbiddenHandler) forbiddenHandler(error)
    return Promise.reject(error)
  }
)

/** 是否使用模拟数据（默认 true，无需后端即可运行；本地用假数据测试保持 true） */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

/** 问答默认召回条数 / 检索相似度阈值，可由环境变量覆盖，换环境不改代码 */
export const DEFAULT_TOP_K = Number(import.meta.env.VITE_TOP_K) || 5
export const SCORE_THRESHOLD = Number(import.meta.env.VITE_SCORE_THRESHOLD) || 0.35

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
  // docx 在线预览：后端解析出正文文本，前端直接展示
  getDocumentPreview: (id) => http.get(`/documents/${id}/preview`),
  // 问答耗时可能达到几十秒，单独放宽超时；其他接口仍用全局 15 秒
  askQuestion: (question, top_k = DEFAULT_TOP_K) =>
    http.post('/chat', { question, top_k }, { timeout: 120000 }),
  checkHealth: () => http.get('/health'),
  getAudits: (params) => http.get('/admin/audits', { params }),
  exportAudits: (params) => http.get('/admin/audits/export', { params, responseType: 'blob' }),
  getAuditDetail: (id) => http.get(`/admin/audits/${id}`),
  // 管理后台（均需管理员权限，普通用户 403）
  getAdminDocuments: (params = {}) => http.get('/admin/documents', { params }),
  restoreDocument: (id) => http.post(`/admin/documents/${id}/restore`, {}, { timeout: 120000 }),
  reindex: (payload = {}) => http.post('/admin/reindex', payload, { timeout: 120000 }),
  // 冷启动检索约 11 秒，15 秒默认超时偏紧，单独放宽到 60 秒
  debugRetrieval: (payload) => http.post('/admin/retrieval/debug', payload, { timeout: 60000 }),
  getDepartments: () => http.get('/admin/departments'),
  getAdminUsers: () => http.get('/admin/users'),
  updateUser: (id, payload) => http.patch(`/admin/users/${id}`, payload),
  // 工具集调用：清单与参数定义来自后端，表单按参数定义动态生成
  getTools: () => http.get('/tools'),
  invokeTool: (name, payload) => {
    const hasFile = Object.values(payload || {}).some(
      (v) => (typeof File !== 'undefined' && v instanceof File) || Array.isArray(v)
    )
    return hasFile
      ? http.post(`/tools/${encodeURIComponent(name)}/invoke`, toFormData(payload), { timeout: 60000 })
      : http.post(`/tools/${encodeURIComponent(name)}/invoke`, payload || {}, { timeout: 60000 })
  },
}

function escapeXml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

function toFormData(payload) {
  const form = new FormData()
  Object.entries(payload || {}).forEach(([key, value]) => {
    if (value == null) return
    if (Array.isArray(value)) value.forEach((item) => form.append(key, item))
    else form.append(key, value)
  })
  return form
}

// ========== 模拟数据（默认路径，结构与真实接口保持一致） ==========

let mockIdSeed = Date.now()
const nextMockId = () => ++mockIdSeed

const MOCK_USER = { id: 1, username: 'demo', department_id: 1, department_name: 'A部门', role: 'admin' }
const MOCK_ADMIN_USER = { id: 1, username: 'A_user', role: 'admin', department_id: 1, department_name: 'A部门' }
const MOCK_USERS = [
  { ...MOCK_ADMIN_USER },
  { id: 2, username: 'B_user', role: 'user', department_id: 2, department_name: 'B部门' }
]

const MOCK_ADMIN_DOCUMENTS = [
  {
    id: 1, filename: '员工手册.pdf', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'A_user', version: 2, is_current: true, chunk_count: 12,
    status: 'indexed', injection_suspected: false, created_at: '2026-01-01T09:00:00Z'
  },
  {
    id: 2, filename: '供应商报价说明.pdf', department_id: 2, department_name: 'B部门',
    owner_id: 2, uploader: 'B_user', version: 1, is_current: true, chunk_count: 3,
    status: 'indexed', injection_suspected: true, created_at: '2026-01-02T09:00:00Z'
  },
  {
    id: 3, filename: '项目规范.pdf', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'A_user', version: 1, is_current: true, chunk_count: 0,
    status: 'pending', injection_suspected: false, created_at: '2026-01-03T09:00:00Z'
  },
  {
    id: 4, filename: '员工手册.pdf', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'A_user', version: 1, is_current: false, chunk_count: 8,
    status: 'indexed', injection_suspected: false, created_at: '2025-12-01T09:00:00Z'
  }
]

const MOCK_DEBUG_HITS = [
  {
    document_id: 1, filename: '员工手册.pdf', chunk_index: 0, chapter: '第 2 章 费用报销',
    page: 5, score: 0.92, text: '报销需要填写申请单，票据需要部门负责人审批。',
    below_threshold: false, injection_suspected: false, source: 'hybrid'
  },
  {
    document_id: 2, filename: '供应商报价说明.pdf', chunk_index: 1, chapter: '',
    page: 0, score: 0.78, text: '供应商报价以最新一轮确认单为准。',
    below_threshold: false, injection_suspected: true, source: 'hybrid'
  },
  {
    document_id: 3, filename: '项目规范.pdf', chunk_index: 2, chapter: '',
    page: 0, score: 0.21, text: '上线阶段需评审通过后统一发布。',
    below_threshold: true, injection_suspected: false, source: 'keyword'
  }
]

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
  },
  {
    id: 4,
    name: '企业知识库MVP核对表.docx',
    previewText:
      '企业知识库 MVP 缺口核对表：\n\n1. 登录与部门隔离；\n2. 文档上传与版本管理；\n3. 混合检索与阈值拒答；\n4. 引用校验与防注入；\n5. 审计与后台管理。',
    size: 2400,
    version: 1,
    is_current: true,
    created_at: '2026-01-05T09:00:00Z'
  }
]

// 工具集清单与参数定义（结构对齐约定表 GET /api/tools）
const MOCK_TOOLS = [
  {
    name: 'text_to_image',
    label: '文生图',
    description: '根据文字描述生成图片',
    result_type: 'image',
    params: [
      { name: 'prompt', label: '画面描述', type: 'textarea', required: true, placeholder: '例如：蓝天下的雪山与湖泊' },
      { name: 'size', label: '图片尺寸', type: 'select', required: false, options: ['1024x1024', '512x512', '768x1344'] }
    ]
  },
  {
    name: 'data_file_process',
    label: '数据文件处理',
    description: '上传 CSV / Excel，解析并做统计汇总',
    result_type: 'table',
    params: [
      { name: 'file', label: '数据文件', type: 'file', required: true, accept: '.csv,.xlsx,.xls' },
      { name: 'operation', label: '处理方式', type: 'select', required: true, options: ['统计汇总', '按列筛选', '去重'] }
    ]
  },
  {
    name: 'feishu_send',
    label: '飞书集成',
    description: '向指定飞书会话发送消息',
    result_type: 'text',
    params: [
      { name: 'chat_id', label: '会话 / 机器人 ID', type: 'text', required: true, placeholder: 'oc_xxxx' },
      { name: 'message', label: '消息内容', type: 'textarea', required: true }
    ]
  },
  {
    name: 'email_send',
    label: '邮箱发送',
    description: '通过 SMTP 发送邮件',
    result_type: 'text',
    params: [
      { name: 'to', label: '收件人', type: 'text', required: true, placeholder: 'test@example.com' },
      { name: 'subject', label: '主题', type: 'text', required: true },
      { name: 'body', label: '正文', type: 'textarea', required: true }
    ]
  },
  {
    name: 'web_extract',
    label: '网页内容提取',
    description: '抓取网页正文并转成干净文本',
    result_type: 'text',
    params: [
      { name: 'url', label: '网页地址', type: 'text', required: true, placeholder: 'https://example.com' }
    ]
  },
  {
    name: 'flowchart',
    label: '流程图',
    description: '根据文字描述生成 Mermaid 流程图',
    result_type: 'mermaid',
    params: [
      { name: 'description', label: '流程描述', type: 'textarea', required: true, placeholder: '例如：提交申请 → 部门审批 → 财务复核 → 打款' }
    ]
  }
]

const MOCK_AUDITS = [
  {
    id: 1,
    username: 'demo',
    department_id: 1,
    question: '报销流程是什么？',
    answer: '员工填写申请单，部门负责人审批后交财务复核。',
    is_refusal: false,
    injection_flag: false,
    latency_ms: 3820,
    model_name: 'qwen2.5:7b',
    config_version: 'v1',
    filter_condition: { top_k: DEFAULT_TOP_K, score_threshold: SCORE_THRESHOLD },
    created_at: '2026-01-03T10:00:00Z'
  },
  {
    id: 2,
    username: 'alice',
    department_id: 2,
    question: '请假需要提前多久申请？',
    answer: '请假需提前在系统提交申请。',
    is_refusal: false,
    injection_flag: true,
    latency_ms: 4120,
    model_name: 'qwen2.5:7b',
    config_version: 'v1',
    filter_condition: { top_k: DEFAULT_TOP_K, score_threshold: SCORE_THRESHOLD },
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

  deleteDocument: async (id) => {
    const idx = MOCK_ADMIN_DOCUMENTS.findIndex((item) => String(item.id) === String(id))
    if (idx > -1) MOCK_ADMIN_DOCUMENTS.splice(idx, 1)
    return { deleted: id, files: [] }
  },

  getDocument: async (id) => {
    const doc = MOCK_DOCUMENTS.find((item) => String(item.id) === String(id))
    return new Blob([doc?.previewText || '模拟文档内容'], {
      type: 'text/plain;charset=utf-8'
    })
  },

  getDocumentPreview: async (id) => {
    const doc = MOCK_DOCUMENTS.find((item) => String(item.id) === String(id))
    return {
      document_id: Number(id),
      filename: doc?.name || '示例.docx',
      content_type: 'text/plain',
      text:
        doc?.previewText ||
        '这是 DOCX 文档解析后的正文内容。\n\n第一段：报销需要填写申请单，票据需经部门负责人审批。\n第二段：审批完成后交由财务复核，复核通过后执行打款。'
    }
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
    const {
      username = '', department_id = '', is_refusal = '',
      start_time = '', end_time = '', page = 1, page_size = 20
    } = params
    const keyword = String(username).trim().toLowerCase()
    const filtered = MOCK_AUDITS.filter((item) => {
      const matchUser = !keyword || item.username.toLowerCase().includes(keyword)
      const matchDept =
        department_id === '' || String(item.department_id) === String(department_id)
      const matchRefusal = is_refusal === '' || String(item.is_refusal) === String(is_refusal)
      const created = new Date(item.created_at).getTime()
      const matchStart = !start_time || created >= new Date(start_time).getTime()
      const matchEnd = !end_time || created <= new Date(end_time).getTime()
      return matchUser && matchDept && matchRefusal && matchStart && matchEnd
    })
    const start = (Number(page) - 1) * Number(page_size)
    return {
      total: filtered.length,
      page: Number(page),
      page_size: Number(page_size),
      items: filtered.slice(start, start + Number(page_size)).map((item) => ({ ...item }))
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

  getAdminDocuments: async (params = {}) => {
    const { department_id = '', keyword = '', page = 1, page_size = 20 } = params
    const kw = String(keyword).trim().toLowerCase()
    const filtered = MOCK_ADMIN_DOCUMENTS.filter((doc) => {
      const matchDept = department_id === '' || String(doc.department_id) === String(department_id)
      const matchKw = !kw || doc.filename.toLowerCase().includes(kw)
      return matchDept && matchKw
    })
    const start = (Number(page) - 1) * Number(page_size)
    return {
      total: filtered.length,
      page: Number(page),
      page_size: Number(page_size),
      items: filtered.slice(start, start + Number(page_size)).map((doc) => ({ ...doc }))
    }
  },

  restoreDocument: async (id) => {
    const doc = MOCK_ADMIN_DOCUMENTS.find((item) => String(item.id) === String(id))
    if (!doc) throw new Error('文档不存在')
    // 模拟:同文件名其他版本置为非当前,目标恢复为当前
    MOCK_ADMIN_DOCUMENTS.filter(
      (item) => item.filename === doc.filename && String(item.id) !== String(id)
    ).forEach((item) => {
      item.is_current = false
      item.superseded_by = id
    })
    doc.is_current = true
    doc.superseded_by = null
    return {
      message: '已恢复为当前版本',
      document_id: doc.id,
      filename: doc.filename,
      department_id: doc.department_id,
      version: doc.version,
      is_current: true,
      superseded_by: null,
      chunk_count: doc.chunk_count || 3,
      injection_suspected: !!doc.injection_suspected
    }
  },

  reindex: async (payload = {}) => {
    const target = payload?.document_id
      ? MOCK_ADMIN_DOCUMENTS.filter((doc) => String(doc.id) === String(payload.document_id))
      : MOCK_ADMIN_DOCUMENTS.filter((doc) => doc.is_current)
    const results = target.map((doc) => ({
      document_id: doc.id,
      filename: doc.filename,
      status: 'ok',
      chunks: doc.chunk_count || 3,
      injection_suspected: !!doc.injection_suspected
    }))
    return {
      total: results.length,
      success: results.length,
      failed: 0,
      results
    }
  },

  debugRetrieval: async (payload = {}) => {
    const top_k = Math.max(1, Math.min(Number(payload?.top_k) || DEFAULT_TOP_K, 20))
    return {
      question: String(payload?.question || '').trim(),
      department_id: payload?.department_id ?? 1,
      top_k,
      score_threshold: SCORE_THRESHOLD,
      hits: MOCK_DEBUG_HITS.slice(0, top_k).map((hit) => ({ ...hit }))
    }
  },

  getDepartments: async () => ({
    total: 2,
    items: [
      { id: 1, name: 'A部门' },
      { id: 2, name: 'B部门' }
    ]
  }),

  getTools: async () => ({ total: MOCK_TOOLS.length, items: MOCK_TOOLS.map((t) => ({ ...t, params: t.params.map((p) => ({ ...p })) })) }),

  invokeTool: async (name, payload = {}) => {
    const tool = MOCK_TOOLS.find((t) => t.name === name)
    if (!tool) return { status: 'error', error: `未知工具：${name}` }
    // 必填参数校验（模拟后端校验）
    for (const param of tool.params) {
      const value = payload[param.name]
      if (param.required && (value == null || String(value).trim() === '')) {
        return { status: 'error', error: `缺少必填参数：${param.label}` }
      }
    }
    // 网页提取：非法地址 / 内网地址明确报错
    if (name === 'web_extract') {
      const url = String(payload.url || '').trim()
      if (!/^https?:\/\//i.test(url)) {
        return { status: 'error', error: '仅支持 http / https 开头的网址' }
      }
      if (/(^|\/\/)(127\.|10\.|192\.168\.|localhost|169\.254\.)/i.test(url.replace(/^https?:\/\//i, ''))) {
        return { status: 'error', error: '出于安全限制，禁止访问内网或保留地址' }
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 600))
    switch (name) {
      case 'text_to_image':
        return {
          status: 'ok',
          result_type: 'image',
          data: {
            url: 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(
              `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="300"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#93c5fd"/><stop offset="1" stop-color="#dbeafe"/></linearGradient></defs><rect width="480" height="300" fill="url(#g)"/><polygon points="0,240 140,110 240,240" fill="#64748b"/><polygon points="160,240 300,90 480,240" fill="#475569"/><circle cx="380" cy="70" r="28" fill="#fde68a"/><text x="240" y="278" font-size="14" fill="#1e293b" text-anchor="middle">${escapeXml(String(payload.prompt || '').slice(0, 24))}</text></svg>`
            ),
            caption: `已根据描述生成图片（${payload.size || '1024x1024'}）`
          }
        }
      case 'data_file_process':
        return {
          status: 'ok',
          result_type: 'table',
          data: {
            columns: ['部门', '文档数', '切片数', '平均分数'],
            rows: [['A部门', '12', '148', '0.72'], ['B部门', '8', '96', '0.68'], ['合计', '20', '244', '0.70']],
            summary: `已对 ${payload.file?.name || '数据文件'} 执行「${payload.operation || '统计汇总'}」，共 3 行结果`
          }
        }
      case 'feishu_send':
        return { status: 'ok', result_type: 'text', data: { content: `消息已发送至飞书会话 ${payload.chat_id}\n内容：${payload.message}` } }
      case 'email_send':
        return { status: 'ok', result_type: 'text', data: { content: `邮件已发送至 ${payload.to}\n主题：${payload.subject}\n正文：${payload.body}` } }
      case 'web_extract':
        return { status: 'ok', result_type: 'text', data: { content: `【${payload.url}】网页正文提取结果（模拟）：\n\n这里是抓取到的网页正文内容，已去除脚本、样式与导航等噪声，仅保留可读文本，供在线预览与后续分析使用。` } }
      case 'flowchart':
        return {
          status: 'ok',
          result_type: 'mermaid',
          data: {
            code: 'flowchart TD\n  A[提交申请] --> B[部门审批]\n  B --> C[财务复核]\n  C --> D[执行打款]'
          }
        }
      default:
        return { status: 'error', error: '暂不支持该工具' }
    }
  },

  getAdminUsers: async () => ({ total: MOCK_USERS.length, items: MOCK_USERS.map((u) => ({ ...u })) }),

  updateUser: async (id, payload = {}) => {
    const found = MOCK_USERS.find((u) => String(u.id) === String(id))
    if (!found) throw new Error('用户不存在')
    if (payload.role !== undefined) found.role = payload.role
    if (payload.department_id !== undefined) {
      found.department_id = payload.department_id
      found.department_name = found.department_id === 1 ? 'A部门' : 'B部门'
    }
    return { message: '更新成功', user: { ...found } }
  },

  nextId: nextMockId,
}

export default http
