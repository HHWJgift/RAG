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

// ===== 多源多模态：上传限制与来源口径（与后端 README / 约定表保持一致） =====
export const UPLOAD_ACCEPT =
  '.pdf,.docx,.txt,.md,.jpg,.jpeg,.png,.webp,.mp3,.wav,.m4a,.mp4,.mov'
export const MAX_FILE_SIZE = 50 * 1024 * 1024 // 单文件 50MB（MEDIA_MAX_BYTES 默认同值）
export const MAX_IMAGE_DIMENSION = 8000 // 图片长宽上限（IMAGE_MAX_WIDTH/HEIGHT）
export const MAX_MEDIA_DURATION_SECONDS = 600 // 音视频时长上限 10 分钟（MEDIA_MAX_DURATION_SECONDS）
export const UPLOAD_TIP =
  '支持 PDF / DOCX / TXT / MD / 图片 / 音视频 · 单文件 ≤50MB · 音视频 ≤10 分钟'

export const SOURCE_TYPE_LABELS = {
  upload: '本地上传',
  local: '本地',
  web: '网页',
  ftp: 'FTP',
  db: '数据库',
  api: 'API'
}

export function sourceTypeLabel(type) {
  return SOURCE_TYPE_LABELS[type] || type || '本地上传'
}

export function getFileCategory(filename) {
  const ext = String(filename || '').split('.').pop().toLowerCase()
  if (['jpg', 'jpeg', 'png', 'webp'].includes(ext)) return 'image'
  if (['mp3', 'wav', 'm4a', 'mp4', 'mov'].includes(ext)) return 'media'
  return 'document'
}

/** 秒数 -> mm:ss，用于音视频片段时间戳展示 */
export function formatTimestamp(seconds) {
  if (seconds == null || seconds === '' || Number.isNaN(Number(seconds))) return ''
  const total = Math.max(0, Math.floor(Number(seconds)))
  const m = String(Math.floor(total / 60)).padStart(2, '0')
  const s = String(total % 60).padStart(2, '0')
  return `${m}:${s}`
}

/** 来源地址或文件名：优先展示 source_url / source_path，其次 filename / name */
export function sourceAddress(source = {}) {
  return (
    source.source_url ||
    source.source_path ||
    source.filename ||
    source.name ||
    '未知来源'
  )
}

/** 来源定位：页码 / 时间戳 / 帧位置，供列表与引用弹窗统一显示 */
export function sourceLocationText(source = {}) {
  const parts = []
  if (source.page) parts.push(`第 ${source.page} 页`)
  const ts = formatTimestamp(source.timestamp ?? source.frame_pos)
  if (ts) parts.push(`第 ${ts} 秒`)
  return parts.join(' · ')
}

// ===== 智能问数：问答模式（取数来源，与 retrieval_mode 检索通道互不冲突） =====
export const ANSWER_MODES = [
  { value: 'auto', label: '自动判断' },
  { value: 'file', label: '查文件' },
  { value: 'database', label: '查数据库' }
]
export const RESOLVED_MODE_LABELS = { file: '查文件', database: '查数据库' }

/** 后端错误码 / detail 映射成业务化提示，不把原始技术报错直接展示给用户 */
export function friendlyQueryError(err) {
  const data = err?.response?.data
  const raw = typeof data === 'string'
    ? data
    : data?.detail || data?.message || err?.message || ''
  const text = String(raw)
  const rules = [
    [/生成查询失败|sql_generation_failed|生成\s*sql\s*失败/i, '暂时无法理解这个问题，换个说法再试一次。'],
    [/查询超时|query_timeout|timeout/i, '这次查询耗时过长，已自动停止，可以缩小范围再试。'],
    [/超出行数上限|max_rows|row_limit|行数上限/i, '这次查询涉及的数据量过大，已自动停止，建议缩小时间或范围。'],
    [/无权限访问该表|forbidden|permission|越权|禁止访问/i, '没有权限查询这部分数据，如需使用请联系管理员。'],
    [/查无结果|empty_result|no_result|空结果/i, '没有找到符合条件的数据，可以换个条件再试。']
  ]
  const matched = rules.find(([re]) => re.test(text))
  return matched ? matched[1] : '这次查询没能完成，请稍后重试。'
}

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
  uploadDocument: (formData, onProgress) =>
    http.post('/documents', formData, {
      timeout: 120000,
      onUploadProgress: (e) => {
        if (onProgress && e.total) onProgress(Math.round((e.loaded * 100) / e.total))
      }
    }),
  deleteDocument: (id) => http.delete(`/documents/${id}`),
  getDocument: (id, download = false) =>
    http.get(`/documents/${id}`, { params: { download }, responseType: 'blob' }),
  // docx 在线预览：后端解析出 text/plain 纯文本正文，前端直接展示
  getDocumentPreview: (id) => http.get(`/documents/${id}/preview_text`, { responseType: 'text' }),
  // 问答耗时可能达到几十秒，单独放宽超时；其他接口仍用全局 15 秒
  askQuestion: (question, top_k = DEFAULT_TOP_K, retrieval_mode, answer_mode) =>
    http.post('/chat', {
      question,
      top_k,
      ...(retrieval_mode ? { retrieval_mode } : {}),
      ...(answer_mode ? { answer_mode } : {})
    }, { timeout: 120000 }),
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
  // 知识图谱管理（仅管理员）
  getGraphScenes: () => http.get('/admin/graph/scenes'),
  getGraphNodes: (params = {}) => http.get('/admin/graph/nodes', { params }),
  getGraphNodeNeighbors: (id) => http.get(`/admin/graph/nodes/${encodeURIComponent(id)}/neighbors`),
  importGraph: (formData, mode = 'append') =>
    http.post('/admin/graph/import', formData, { params: { mode }, timeout: 120000 }),
  exportGraph: () => http.get('/admin/graph/export', { responseType: 'blob' }),
  getGraphTemplate: (kind = 'json') =>
    http.get('/admin/graph/template', { params: { kind }, responseType: 'blob' }),
  // 数据源管理（仅管理员，普通用户 403）
  getSources: () => http.get('/admin/sources'),
  createSource: (payload) => http.post('/admin/sources', payload),
  updateSource: (id, payload) => http.patch(`/admin/sources/${id}`, payload),
  deleteSource: (id) => http.delete(`/admin/sources/${id}`),
  syncSource: (id) => http.post(`/admin/sources/${id}/sync`, {}, { timeout: 60000 }),
  getSourceLogs: (id, limit = 50) => http.get(`/admin/sources/${id}/logs`, { params: { limit } }),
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
    status: 'indexed', injection_suspected: false,
    source_type: 'upload', source_url: '', source_path: '员工手册.pdf',
    created_at: '2026-01-01T09:00:00Z'
  },
  {
    id: 2, filename: '供应商报价说明.pdf', department_id: 2, department_name: 'B部门',
    owner_id: 2, uploader: 'B_user', version: 1, is_current: true, chunk_count: 3,
    status: 'indexed', injection_suspected: true,
    source_type: 'upload', source_url: '', source_path: '供应商报价说明.pdf',
    created_at: '2026-01-02T09:00:00Z'
  },
  {
    id: 3, filename: '项目规范.pdf', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'A_user', version: 1, is_current: true, chunk_count: 0,
    status: 'pending', injection_suspected: false,
    source_type: 'upload', source_url: '', source_path: '项目规范.pdf',
    created_at: '2026-01-03T09:00:00Z'
  },
  {
    id: 4, filename: '员工手册.pdf', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'A_user', version: 1, is_current: false, chunk_count: 8,
    status: 'indexed', injection_suspected: false,
    source_type: 'upload', source_url: '', source_path: '员工手册.pdf',
    created_at: '2025-12-01T09:00:00Z'
  },
  {
    id: 5, filename: '公司官网-产品介绍', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'admin', version: 1, is_current: true, chunk_count: 4,
    status: 'indexed', injection_suspected: false,
    source_type: 'web', source_url: 'https://example.com/product', source_path: '',
    created_at: '2026-01-08T09:00:00Z'
  },
  {
    id: 6, filename: '员工花名册', department_id: 1, department_name: 'A部门',
    owner_id: 1, uploader: 'admin', version: 1, is_current: true, chunk_count: 30,
    status: 'indexed', injection_suspected: false,
    source_type: 'db', source_url: 'db://hr/employees', source_path: 'hr.employees',
    created_at: '2026-01-09T09:00:00Z'
  }
]

const MOCK_DEBUG_HITS = [
  {
    document_id: 1, filename: '员工手册.pdf', chunk_index: 0, chapter: '第 2 章 费用报销',
    page: 5, score: 0.92, text: '报销需要填写申请单，票据需要部门负责人审批。',
    below_threshold: false, injection_suspected: false, source: 'hybrid',
    source_type: 'upload', source_url: '', source_path: '员工手册.pdf', timestamp: null, frame_pos: null
  },
  {
    document_id: 2, filename: '供应商报价说明.pdf', chunk_index: 1, chapter: '',
    page: 0, score: 0.78, text: '供应商报价以最新一轮确认单为准。',
    below_threshold: false, injection_suspected: true, source: 'hybrid',
    source_type: 'upload', source_url: '', source_path: '供应商报价说明.pdf', timestamp: null, frame_pos: null
  },
  {
    document_id: 6, filename: '入职培训讲解.mp4', chunk_index: 2, chapter: '',
    page: 0, score: 0.68, text: '考勤制度：工作时间为周一至周五 9:00 - 18:00。',
    below_threshold: false, injection_suspected: false, source: 'hybrid',
    source_type: 'upload', source_url: '', source_path: '入职培训讲解.mp4', timestamp: 12, frame_pos: 12
  },
  {
    document_id: 3, filename: '项目规范.pdf', chunk_index: 2, chapter: '',
    page: 0, score: 0.21, text: '上线阶段需评审通过后统一发布。',
    below_threshold: true, injection_suspected: false, source: 'keyword',
    source_type: 'upload', source_url: '', source_path: '项目规范.pdf', timestamp: null, frame_pos: null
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
    source_type: 'upload',
    source_url: '',
    source_path: '员工手册.pdf',
    source_meta: null,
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
    source_type: 'upload',
    source_url: '',
    source_path: '项目规范.pdf',
    source_meta: null,
    created_at: '2026-01-02T09:00:00Z'
  },
  {
    id: 3,
    name: '员工手册.pdf',
    previewText: '员工手册（旧版）：报销需要填写申请单。',
    size: 1800,
    version: 1,
    is_current: false,
    source_type: 'upload',
    source_url: '',
    source_path: '员工手册.pdf',
    source_meta: null,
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
    source_type: 'upload',
    source_url: '',
    source_path: '企业知识库MVP核对表.docx',
    source_meta: null,
    created_at: '2026-01-05T09:00:00Z'
  },
  {
    id: 5,
    name: '报销流程图.png',
    previewText: '【图片 OCR】报销流程：填写申请单 → 部门负责人审批 → 财务复核 → 打款。',
    size: 51200,
    version: 1,
    is_current: true,
    source_type: 'upload',
    source_url: '',
    source_path: '报销流程图.png',
    source_meta: { media_kind: 'image' },
    created_at: '2026-01-06T09:00:00Z'
  },
  {
    id: 6,
    name: '入职培训讲解.mp4',
    previewText: '【音视频转写 00:00】欢迎参加入职培训，本节介绍公司考勤与请假制度。',
    size: 1048576,
    version: 1,
    is_current: true,
    source_type: 'upload',
    source_url: '',
    source_path: '入职培训讲解.mp4',
    source_meta: { media_kind: 'media', duration_seconds: 180 },
    created_at: '2026-01-07T09:00:00Z'
  },
  {
    id: 7,
    name: '公司官网-产品介绍',
    previewText: '【网页正文】公司专注企业知识管理与智能问答，提供多源知识接入能力。',
    size: 1200,
    version: 1,
    is_current: true,
    source_type: 'web',
    source_url: 'https://example.com/product',
    source_path: '',
    source_meta: null,
    created_at: '2026-01-08T09:00:00Z'
  }
]

// ===== 数据源 mock：5 种来源类型，config 敏感字段按后端规则打码为 *** =====
const MOCK_SOURCES = [
  {
    id: 1,
    type: 'web',
    name: '公司官网',
    config: {
      urls: ['https://example.com/product'],
      headers: { Authorization: '***' }
    },
    department_id: 1,
    visibility: 'department',
    sync_mode: 'manual',
    status: 'success',
    last_sync_at: '2026-01-08T09:00:00Z',
    last_error: null,
    created_at: '2026-01-01T09:00:00Z'
  },
  {
    id: 2,
    type: 'ftp',
    name: '共享资料 FTP',
    config: {
      host: 'ftp.example.com',
      port: 21,
      directory: '/docs',
      username: 'reader',
      password: '***'
    },
    department_id: 1,
    visibility: 'department',
    sync_mode: 'schedule',
    status: 'idle',
    last_sync_at: '2026-01-07T08:00:00Z',
    last_error: null,
    created_at: '2026-01-02T09:00:00Z'
  },
  {
    id: 3,
    type: 'db',
    name: '人事只读库',
    config: {
      dsn: 'postgresql://***@db.example.com:5432/hr',
      table: 'employees'
    },
    department_id: 1,
    visibility: 'department',
    sync_mode: 'manual',
    status: 'failed',
    last_sync_at: '2026-01-09T10:00:00Z',
    last_error: '数据库连接超时，请检查只读账号与网络',
    created_at: '2026-01-03T09:00:00Z'
  },
  {
    id: 4,
    type: 'api',
    name: '制度中心 API',
    config: {
      url: 'https://api.example.com/policies',
      method: 'GET',
      headers: { Authorization: '***' },
      items_path: 'data.items',
      text_field: 'content'
    },
    department_id: 1,
    visibility: 'department',
    sync_mode: 'schedule',
    status: 'success',
    last_sync_at: '2026-01-10T09:00:00Z',
    last_error: null,
    created_at: '2026-01-04T09:00:00Z'
  }
]

const MOCK_SOURCE_LOGS = {
  1: [
    {
      id: 101, source_id: 1, started_at: '2026-01-08T09:00:00Z',
      finished_at: '2026-01-08T09:00:12Z', fetched: 1, success_count: 1,
      fail_count: 0, error: null, status: 'success'
    }
  ],
  2: [
    {
      id: 201, source_id: 2, started_at: '2026-01-07T08:00:00Z',
      finished_at: '2026-01-07T08:00:30Z', fetched: 8, success_count: 8,
      fail_count: 0, error: null, status: 'success'
    }
  ],
  3: [
    {
      id: 301, source_id: 3, started_at: '2026-01-09T10:00:00Z',
      finished_at: '2026-01-09T10:00:15Z', fetched: 0, success_count: 0,
      fail_count: 0, error: '数据库连接超时，请检查只读账号与网络', status: 'failed'
    }
  ],
  4: [
    {
      id: 401, source_id: 4, started_at: '2026-01-10T09:00:00Z',
      finished_at: '2026-01-10T09:00:08Z', fetched: 20, success_count: 20,
      fail_count: 0, error: null, status: 'success'
    }
  ]
}

// ===== 知识图谱 mock：两套院系应用场景，节点合计 > 100 =====
const MOCK_GRAPH_SCENES = [
  { id: 'teaching', name: '教学培养方案', description: '院系、专业、课程与教师的关系图谱', department_id: 1 },
  { id: 'student_affairs', name: '学生事务与制度流程', description: '制度、流程、实验室与负责人的关系图谱', department_id: 1 }
]

function buildMockGraph() {
  const nodes = []
  const relations = []
  const depts = ['计算机学院', '软件学院', '人工智能学院', '数据科学学院']
  const majors = ['计算机科学与技术', '软件工程', '智能科学与技术', '数据科学与大数据技术']
  const teachers = ['张教授', '李教授', '王教授', '陈教授', '刘教授', '赵教授', '孙教授', '周教授']
  const courses = [
    '数据结构', '操作系统', '计算机网络', '数据库原理', '编译原理', '机器学习', '深度学习',
    '软件工程导论', '算法设计', '分布式系统', '自然语言处理', '计算机视觉', '大数据技术',
    '人工智能导论', '程序设计基础', '线性代数', '概率论', '离散数学', '系统架构', '数据挖掘'
  ]
  const policies = ['学籍管理规定', '奖学金评定办法', '请假审批流程', '实验室安全规范', '毕业论文管理办法']
  const labs = ['智能计算实验室', '大数据实验室', '软件工程实验室', '视觉与语言实验室']
  let nid = 1
  let rid = 1
  const addNode = (scene_id, name, entity_type, properties = {}) => {
    const id = `n${nid++}`
    nodes.push({ id, scene_id, name, entity_type, aliases: [], properties, source_doc: `${name}.docx`, department_id: 1 })
    return id
  }
  const addRel = (scene_id, from, to, relation_type, properties = {}) => {
    relations.push({ id: `r${rid++}`, scene_id, from, to, relation_type, properties })
  }
  // 场景一：教学培养方案
  const deptIds = depts.map((d) => addNode('teaching', d, '院系', { 类型: '院系' }))
  const majorIds = majors.map((m) => addNode('teaching', m, '专业', { 类型: '专业' }))
  const teacherIds = teachers.map((t) => addNode('teaching', t, '教师', { 职称: '教授' }))
  const courseIds = courses.map((c) => addNode('teaching', c, '课程', { 学分: 3 }))
  majorIds.forEach((m, i) => addRel('teaching', m, deptIds[i % deptIds.length], '隶属'))
  deptIds.forEach((d, i) => addRel('teaching', d, majorIds[i % majorIds.length], '开设'))
  courseIds.forEach((c, i) => {
    addRel('teaching', majorIds[i % majorIds.length], c, '包含')
    addRel('teaching', teacherIds[i % teacherIds.length], c, '负责')
    if (i >= 3) addRel('teaching', c, courseIds[i - 3], '先修')
  })
  // 场景二：学生事务与制度流程
  const policyIds = policies.map((p) => addNode('student_affairs', p, '制度', { 生效年份: 2025 }))
  const labIds = labs.map((l) => addNode('student_affairs', l, '实验室', { 开放: true }))
  const affairTeachers = teachers.map((t) => addNode('student_affairs', t, '教师', { 职称: '教授' }))
  const steps = ['提交申请', '辅导员初审', '院系审批', '教务备案', '办结归档']
  const stepIds = steps.map((s) => addNode('student_affairs', s, '流程', { 环节: s }))
  const moreCourses = courses.slice(0, 15).map((c) => addNode('student_affairs', `${c}实践`, '课程', { 学分: 2 }))
  stepIds.forEach((s, i) => {
    if (i > 0) addRel('student_affairs', stepIds[i - 1], s, '包含')
  })
  labIds.forEach((l, i) => {
    addRel('student_affairs', l, affairTeachers[i % affairTeachers.length], '负责')
    addRel('student_affairs', policyIds[i % policyIds.length], l, '适用')
  })
  policyIds.forEach((p, i) => addRel('student_affairs', p, stepIds[i % stepIds.length], '适用'))
  moreCourses.forEach((c, i) => addRel('student_affairs', labIds[i % labIds.length], c, '开设'))
  // 扩展实体：使两套院系应用场景图谱合计节点数超过 100
  const extraDepts = ['信息与通信学院', '网络空间安全学院']
  const extraMajors = ['网络空间安全', '信息工程']
  const extraTeachers = ['吴教授', '郑教授', '冯教授', '何教授', '高教授', '马教授']
  const extraCourses = [
    'Web前端开发', '移动应用开发', '云计算基础', '容器技术', '信息安全导论', '密码学基础',
    '嵌入式系统', '物联网技术', '机器人学', '知识图谱', '信息检索', '推荐系统',
    '软件测试', '项目管理', '人机交互', '数字图像处理'
  ]
  const textbooks = [
    '数据结构教程', '操作系统概念', '数据库系统概论', '编译原理与实践', '机器学习导论',
    '软件工程实践', '计算机网络教程', '算法导论', '人工智能基础', '离散数学及其应用',
    '线性代数教程', '概率论与数理统计'
  ]
  const extraPolicies = ['学生社团管理办法', '宿舍管理规定', '困难补助评定办法']
  const extraLabs = ['信息安全实验室', '嵌入式实验室']
  const clubs = [
    '计算机学会', '开源社区', '机器人协会', '人工智能兴趣小组', '网络安全社团',
    '大数据俱乐部', 'ACM竞赛队', '软件创新工坊', '数学建模协会', '志愿服务队'
  ]
  const extraDeptIds = extraDepts.map((d) => addNode('teaching', d, '院系', { 类型: '院系' }))
  const extraMajorIds = extraMajors.map((m) => addNode('teaching', m, '专业', { 类型: '专业' }))
  const extraTeacherIds = extraTeachers.map((t) => addNode('teaching', t, '教师', { 职称: '教授' }))
  const extraCourseIds = extraCourses.map((c) => addNode('teaching', c, '课程', { 学分: 3 }))
  const textbookIds = textbooks.map((t) => addNode('teaching', t, '教材', { 类型: '教材' }))
  extraMajorIds.forEach((m, i) => addRel('teaching', m, extraDeptIds[i % extraDeptIds.length], '隶属'))
  extraDeptIds.forEach((d, i) => addRel('teaching', d, extraMajorIds[i % extraMajorIds.length], '开设'))
  extraCourseIds.forEach((c, i) => {
    addRel('teaching', extraMajorIds[i % extraMajorIds.length], c, '包含')
    addRel('teaching', extraTeacherIds[i % extraTeacherIds.length], c, '负责')
    addRel('teaching', c, textbookIds[i % textbookIds.length], '配套')
  })
  const extraPolicyIds = extraPolicies.map((p) => addNode('student_affairs', p, '制度', { 生效年份: 2025 }))
  const extraLabIds = extraLabs.map((l) => addNode('student_affairs', l, '实验室', { 开放: true }))
  const clubIds = clubs.map((c) => addNode('student_affairs', c, '社团', { 类型: '学生社团' }))
  extraLabIds.forEach((l, i) => {
    addRel('student_affairs', l, affairTeachers[i % affairTeachers.length], '负责')
    addRel('student_affairs', extraPolicyIds[i % extraPolicyIds.length], l, '适用')
  })
  clubIds.forEach((c, i) => {
    addRel('student_affairs', extraPolicyIds[i % extraPolicyIds.length], c, '适用')
    addRel('student_affairs', c, affairTeachers[i % affairTeachers.length], '指导')
    addRel('student_affairs', c, extraLabIds[i % extraLabIds.length], '依托')
  })
  return { nodes, relations }
}
const MOCK_GRAPH = buildMockGraph()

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

// 智能问数 mock：典型统计问题的结论、结构化表格与查询依据
const MOCK_QUERY_CASES = [
  {
    keywords: ['男生', '软件技术'],
    answer: '2026 级软件技术专业共有 128 名男生。',
    columns: ['年级', '专业', '性别', '人数'],
    rows: [['2026', '软件技术', '男', '128']],
    tables: ['students', 'majors'],
    sql: "SELECT s.grade, m.name AS major, s.gender, COUNT(*) AS cnt FROM students s JOIN majors m ON s.major_id = m.id WHERE s.grade = '2026' AND m.name = '软件技术' AND s.gender = '男' GROUP BY s.grade, m.name, s.gender"
  },
  {
    keywords: ['平均', '成绩'],
    answer: '2026 级软件技术专业平均成绩为 82.6 分。',
    columns: ['年级', '专业', '平均分'],
    rows: [['2026', '软件技术', '82.6']],
    tables: ['scores', 'students'],
    sql: "SELECT s.grade, m.name AS major, ROUND(AVG(sc.score), 1) AS avg_score FROM scores sc JOIN students s ON sc.student_id = s.id JOIN majors m ON s.major_id = m.id WHERE s.grade = '2026' AND m.name = '软件技术' GROUP BY s.grade, m.name"
  },
  {
    keywords: ['排名', '最多', '前'],
    answer: '按在读人数排名，前三位专业依次为软件技术、计算机应用、人工智能。',
    columns: ['排名', '专业', '在读人数'],
    rows: [['1', '软件技术', '386'], ['2', '计算机应用', '312'], ['3', '人工智能', '245']],
    tables: ['students', 'majors'],
    sql: 'SELECT m.name AS major, COUNT(*) AS cnt FROM students s JOIN majors m ON s.major_id = m.id GROUP BY m.name ORDER BY cnt DESC LIMIT 3'
  },
  {
    keywords: ['2025', '入学', '时间筛选'],
    answer: '2025 年入学学生共 1,204 人。',
    columns: ['入学年份', '人数'],
    rows: [['2025', '1204']],
    tables: ['students'],
    sql: "SELECT enroll_year, COUNT(*) AS cnt FROM students WHERE enroll_year = 2025 GROUP BY enroll_year"
  }
]

const MOCK_DEFAULT_QUERY = {
  answer: '当前在读学生共 2,317 人，分布在 12 个专业。',
  columns: ['统计项', '数值'],
  rows: [['在读学生数', '2317'], ['专业数', '12']],
  tables: ['students', 'majors'],
  sql: 'SELECT COUNT(DISTINCT s.id) AS students, COUNT(DISTINCT m.id) AS majors FROM students s JOIN majors m ON s.major_id = m.id'
}

// 自动路由：需聚合计算的问题走数据库问答，制度/文件类问题走本地文件问答
const DB_QUESTION_RE = /(有多少|多少|几人|几名|统计|排名|平均|最高|最低|最新|总数|总人数|数量|占比|合计|求和|分布|各.*人数|同比|环比|前\s*\d|人数)/

const MOCK_QUERY_NOTICES = [
  { re: /(查无结果|空结果|不存在|没有数据)/, type: 'empty', message: '没有找到符合条件的数据，可以换个条件再试。' },
  { re: /(查询超时|超时)/, type: 'error', message: '这次查询耗时过长，已自动停止，可以缩小范围再试。' },
  { re: /(超出行数|全表|拉取全表|数据量过大)/, type: 'error', message: '这次查询涉及的数据量过大，已自动停止，建议缩小时间或范围。' },
  { re: /(无权限|越权|敏感表|其他部门)/, type: 'blocked', message: '没有权限查询这部分数据，如需使用请联系管理员。' },
  { re: /(生成失败|修改数据|删除数据|插入数据|写入)/, type: 'blocked', message: '出于数据安全考虑，只支持查询，不支持修改或删除数据。' }
]

function mockQueryAnswer(text, answerMode, retrievalMode) {
  const base = {
    sources: [],
    retrieval_mode: retrievalMode,
    answer_mode: answerMode,
    resolved_mode: 'database',
    query_result: null,
    query_basis: null,
    query_notice: null
  }
  const notice = MOCK_QUERY_NOTICES.find((item) => item.re.test(text))
  if (notice) {
    return {
      ...base,
      answer: notice.message,
      query_notice: { type: notice.type, message: notice.message }
    }
  }
  const found = MOCK_QUERY_CASES.find((c) => c.keywords.some((k) => text.includes(k))) || MOCK_DEFAULT_QUERY
  return {
    ...base,
    answer: found.answer,
    query_result: { columns: found.columns, rows: found.rows },
    query_basis: { tables: found.tables, sql: found.sql, row_count: found.rows.length }
  }
}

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

  uploadDocument: async (files, onProgress) => {
    if (typeof onProgress === 'function') onProgress(50)
    const results = Array.from(files || []).map((file) => {
      const document_id = nextMockId()
      const filename = file.name || `document-${document_id}.txt`
      return {
        filename,
        status: 'ok',
        document_id,
        chunks: 1,
        size: file.size ?? 0,
        source_type: 'upload',
        source_url: '',
        source_path: filename
      }
    })
    if (typeof onProgress === 'function') onProgress(100)
    return results
  },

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

  // 与真实后端 /api/documents/{id}/preview_text 对齐：直接返回 text/plain 纯文本
  getDocumentPreview: async (id) => {
    const doc = MOCK_DOCUMENTS.find((item) => String(item.id) === String(id))
    return (
      doc?.previewText ||
      '这是 DOCX 文档解析后的正文内容。\n\n第一段：报销需要填写申请单，票据需经部门负责人审批。\n第二段：审批完成后交由财务复核，复核通过后执行打款。'
    )
  },

  askQuestion: async (question, top_k = DEFAULT_TOP_K, retrieval_mode = 'rag', answer_mode = 'auto') => {
    await new Promise((resolve) => setTimeout(resolve, 1400))
    const text = String(question || '')
    const resolved =
      answer_mode === 'auto' ? (DB_QUESTION_RE.test(text) ? 'database' : 'file') : answer_mode
    if (resolved === 'database') return mockQueryAnswer(text, answer_mode, retrieval_mode)
    const fileBase = {
      answer_mode: answer_mode,
      resolved_mode: 'file',
      query_result: null,
      query_basis: null,
      query_notice: null
    }
    if (retrieval_mode === 'graphrag') {
      // 模拟图谱问答：命中实体时返回图谱溯源，否则明确提示无图谱依据
      const text = String(question || '')
      const matched = MOCK_GRAPH.nodes.filter((n) => n.name && text.includes(n.name))
      if (!matched.length) {
        return {
          answer: '知识图谱中没有找到与本次问题相关的实体依据，无法基于图谱回答。请换用 RAG 模式或调整问题。',
          sources: [],
          retrieval_mode: 'graphrag',
          graph_provenance: null,
          ...fileBase
        }
      }
      const node = matched[0]
      const rels = MOCK_GRAPH.relations.filter((r) => r.from === node.id || r.to === node.id)
      return {
        answer: `根据知识图谱，${node.name}（${node.entity_type}）关联 ${rels.length} 条关系，涉及相邻节点与来源文档。`,
        sources: [],
        retrieval_mode: 'graphrag',
        graph_provenance: {
          nodes: [node, ...rels.slice(0, 4).map((r) => MOCK_GRAPH.nodes.find((n) => n.id === (r.from === node.id ? r.to : r.from))).filter(Boolean)],
          relations: rels.slice(0, 4).map((r) => ({
            from: MOCK_GRAPH.nodes.find((n) => n.id === r.from)?.name || r.from,
            relation_type: r.relation_type,
            to: MOCK_GRAPH.nodes.find((n) => n.id === r.to)?.name || r.to
          })),
          source_docs: [...new Set([node.source_doc])]
        },
        ...fileBase
      }
    }
    return {
      ...fileBase,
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
          text: '报销需要填写申请单，票据需要部门负责人审批。',
          source_type: 'upload',
          source_url: '',
          source_path: '员工手册.pdf',
          timestamp: null,
          frame_pos: null
        },
        {
          name: '入职培训讲解.mp4',
          filename: '入职培训讲解.mp4',
          document_id: 6,
          chunk_index: 2,
          chapter: '',
          page: 0,
          score: 0.86,
          text: '考勤制度：工作时间为周一至周五 9:00 - 18:00。',
          source_type: 'upload',
          source_url: '',
          source_path: '入职培训讲解.mp4',
          timestamp: 12,
          frame_pos: 12
        }
      ],
      retrieval_mode: 'rag'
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
    const retrieval_mode = payload?.retrieval_mode || 'rag'
    const base = {
      question: String(payload?.question || '').trim(),
      department_id: payload?.department_id ?? 1,
      top_k,
      retrieval_mode,
      score_threshold: SCORE_THRESHOLD
    }
    if (retrieval_mode === 'graphrag') {
      const text = String(payload?.question || '')
      const matched = MOCK_GRAPH.nodes.filter((n) => n.name && text.includes(n.name))
      const nodes = (matched.length ? matched : MOCK_GRAPH.nodes.slice(0, 3)).slice(0, 5)
      const rels = MOCK_GRAPH.relations
        .filter((r) => nodes.some((n) => n.id === r.from || n.id === r.to))
        .slice(0, 6)
        .map((r) => ({
          from: MOCK_GRAPH.nodes.find((n) => n.id === r.from)?.name || r.from,
          relation_type: r.relation_type,
          to: MOCK_GRAPH.nodes.find((n) => n.id === r.to)?.name || r.to
        }))
      return { ...base, hits: [], graph_hits: { nodes, relations: rels } }
    }
    return { ...base, hits: MOCK_DEBUG_HITS.slice(0, top_k).map((hit) => ({ ...hit })) }
  },

  getGraphScenes: async () => ({
    total: MOCK_GRAPH_SCENES.length,
    total_nodes: MOCK_GRAPH.nodes.length,
    total_relations: MOCK_GRAPH.relations.length,
    items: MOCK_GRAPH_SCENES.map((s) => ({
      ...s,
      node_count: MOCK_GRAPH.nodes.filter((n) => n.scene_id === s.id).length,
      relation_count: MOCK_GRAPH.relations.filter((r) => r.scene_id === s.id).length,
      entity_types: [...new Set(MOCK_GRAPH.nodes.filter((n) => n.scene_id === s.id).map((n) => n.entity_type))]
    }))
  }),

  getGraphNodes: async (params = {}) => {
    const { scene_id = '', keyword = '', entity_type = '', page = 1, page_size = 20 } = params
    const kw = String(keyword).trim().toLowerCase()
    const filtered = MOCK_GRAPH.nodes.filter((n) => {
      const matchScene = !scene_id || n.scene_id === scene_id
      const matchType = !entity_type || n.entity_type === entity_type
      const matchKw = !kw || n.name.toLowerCase().includes(kw) || (n.aliases || []).some((a) => a.toLowerCase().includes(kw))
      return matchScene && matchType && matchKw
    })
    const start = (Number(page) - 1) * Number(page_size)
    return {
      total: filtered.length,
      page: Number(page),
      page_size: Number(page_size),
      items: filtered.slice(start, start + Number(page_size)).map((n) => ({ ...n }))
    }
  },

  getGraphNodeNeighbors: async (id) => {
    const target = MOCK_GRAPH.nodes.find((n) => n.id === id)
    if (!target) return { node: null, neighbors: [] }
    const rels = MOCK_GRAPH.relations.filter((r) => r.from === id || r.to === id)
    const neighbors = rels.map((r) => {
      const otherId = r.from === id ? r.to : r.from
      const other = MOCK_GRAPH.nodes.find((n) => n.id === otherId)
      return {
        node: other ? { ...other } : null,
        relation_type: r.relation_type,
        direction: r.from === id ? 'out' : 'in'
      }
    }).filter((x) => x.node)
    return { node: { ...target }, neighbors }
  },

  importGraph: async (formData, mode = 'append') => {
    const file = formData?.get?.('file')
    const text = file ? await file.text() : ''
    const errors = []
    const validRows = []
    const isCsv = /\.csv$/i.test(file?.name || '') || (!/^\s*[\[{]/.test(text) && text.includes(','))
    if (isCsv) {
      const lines = text.replace(/\r\n/g, '\n').split('\n')
      const header = (lines.shift() || '').split(',').map((h) => h.trim())
      const nameIdx = header.indexOf('name')
      const typeIdx = header.indexOf('entity_type')
      if (nameIdx < 0 || typeIdx < 0) errors.push({ line: 1, reason: 'CSV 表头缺少 name 或 entity_type 列' })
      lines.forEach((line, i) => {
        if (!line.trim()) return
        const cols = line.split(',').map((c) => c.trim().replace(/^"|"$/g, ''))
        const row = { name: nameIdx >= 0 ? cols[nameIdx] : cols[0], entity_type: typeIdx >= 0 ? cols[typeIdx] : cols[1] }
        if (!row.name || !row.entity_type) {
          errors.push({ line: i + 2, reason: '缺少 name 或 entity_type 字段' })
        } else {
          validRows.push(row)
        }
      })
    } else {
      try {
        const parsed = JSON.parse(text)
        const rows = Array.isArray(parsed) ? parsed : parsed.nodes || []
        rows.forEach((row, i) => {
          if (!row?.name || !row?.entity_type) {
            errors.push({ line: i + 1, reason: '缺少 name 或 entity_type 字段' })
          } else {
            validRows.push(row)
          }
        })
      } catch {
        errors.push({ line: 1, reason: 'JSON 格式错误' })
      }
    }
    if (mode === 'overwrite') MOCK_GRAPH.nodes = []
    let nextId = MOCK_GRAPH.nodes.reduce((m, n) => Math.max(m, Number(String(n.id).replace(/^n/, '')) || 0), 0) + 1
    validRows.forEach((row) => {
      MOCK_GRAPH.nodes.push({
        id: `n${nextId++}`,
        scene_id: row.scene_id || MOCK_GRAPH_SCENES[0].id,
        name: row.name,
        entity_type: row.entity_type,
        aliases: row.aliases || [],
        properties: row.properties || {},
        source_doc: row.source_doc || `${row.name}.docx`,
        department_id: row.department_id ?? 1
      })
    })
    return { mode, imported: validRows.length, failed: errors.length, errors }
  },

  exportGraph: async () =>
    new Blob([JSON.stringify({ nodes: MOCK_GRAPH.nodes, relations: MOCK_GRAPH.relations }, null, 2)], {
      type: 'application/json;charset=utf-8'
    }),

  getGraphTemplate: async (kind = 'json') =>
    new Blob([
      kind === 'csv'
        ? 'name,entity_type,aliases,properties,source_doc\n张教授,教师,,,"教师简介.docx"'
        : JSON.stringify([
            { name: '张教授', entity_type: '教师', aliases: [], properties: { 职称: '教授' }, source_doc: '教师简介.docx' }
          ], null, 2)
    ], { type: kind === 'csv' ? 'text/csv;charset=utf-8' : 'application/json;charset=utf-8' }),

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

  // ===== 数据源管理（仅 admin）=====
  getSources: async () => ({
    total: MOCK_SOURCES.length,
    items: MOCK_SOURCES.map((s) => ({ ...s, config: { ...s.config } }))
  }),

  createSource: async (payload = {}) => {
    const item = {
      id: nextMockId(),
      type: payload.type || 'web',
      name: payload.name || '未命名数据源',
      config: { ...(payload.config || {}) },
      department_id: 1,
      visibility: payload.visibility || 'department',
      sync_mode: payload.sync_mode || 'manual',
      status: 'idle',
      last_sync_at: null,
      last_error: null,
      created_at: new Date().toISOString()
    }
    MOCK_SOURCES.push(item)
    return { ...item, config: { ...item.config } }
  },

  updateSource: async (id, payload = {}) => {
    const found = MOCK_SOURCES.find((s) => String(s.id) === String(id))
    if (!found) throw new Error('数据源不存在')
    if (payload.name !== undefined) found.name = payload.name
    if (payload.config !== undefined) found.config = { ...payload.config }
    if (payload.visibility !== undefined) found.visibility = payload.visibility
    if (payload.sync_mode !== undefined) found.sync_mode = payload.sync_mode
    return { ...found, config: { ...found.config } }
  },

  deleteSource: async (id) => {
    const idx = MOCK_SOURCES.findIndex((s) => String(s.id) === String(id))
    if (idx === -1) throw new Error('数据源不存在')
    MOCK_SOURCES.splice(idx, 1)
    delete MOCK_SOURCE_LOGS[id]
    return { deleted: Number(id) }
  },

  syncSource: async (id) => {
    const found = MOCK_SOURCES.find((s) => String(s.id) === String(id))
    if (!found) throw new Error('数据源不存在')
    if (found.status === 'running') {
      const err = new Error('同源同步正在进行中，请稍后再试')
      err.response = { status: 409 }
      throw err
    }
    found.status = 'running'
    found.last_error = null
    const now = new Date().toISOString()
    const log = {
      id: nextMockId(),
      source_id: found.id,
      started_at: now,
      finished_at: now,
      fetched: 3,
      success_count: 3,
      fail_count: 0,
      error: null,
      status: 'success'
    }
    MOCK_SOURCE_LOGS[id] = [log, ...(MOCK_SOURCE_LOGS[id] || [])]
    found.status = 'success'
    found.last_sync_at = now
    return {
      source_id: found.id,
      status: 'running',
      message: '同步任务已启动'
    }
  },

  getSourceLogs: async (id, limit = 50) => {
    const items = (MOCK_SOURCE_LOGS[id] || []).slice(0, limit).map((l) => ({ ...l }))
    return { total: items.length, items }
  },

  nextId: nextMockId,
}

export default http
