<template>
  <div class="admin-page">
    <header class="admin-header">
      <div>
        <h1>数据源</h1>
        <p>多源知识接入 · 网页 / FTP / 数据库 / API / 本地</p>
      </div>
      <button class="primary-btn" @click="openCreate">＋ 新增数据源</button>
    </header>

    <AdminNav />

    <form class="filters" @submit.prevent="loadSources">
      <select v-model="filters.type" aria-label="按类型筛选">
        <option value="">全部类型</option>
        <option v-for="t in sourceTypes" :key="t.value" :value="t.value">{{ t.label }}</option>
      </select>
      <button type="submit" class="ghost-btn">刷新列表</button>
    </form>

    <div v-if="error" class="admin-error">{{ error }}</div>
    <div v-else-if="loading" class="admin-state">加载中…</div>
    <div v-else class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>类型</th>
            <th>名称</th>
            <th>部门</th>
            <th>状态</th>
            <th>同步方式</th>
            <th>上次同步</th>
            <th>最近错误</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in filteredItems" :key="item.id">
            <td>{{ item.id }}</td>
            <td><span class="badge type-badge">{{ typeLabel(item.type) }}</span></td>
            <td class="ellipsis" :title="item.name">{{ item.name }}</td>
            <td>{{ item.department_id ?? '—' }}</td>
            <td>
              <span class="badge" :class="statusClass(item.status)">{{ statusText(item.status) }}</span>
            </td>
            <td>{{ item.sync_mode === 'schedule' ? '定时' : '手动' }}</td>
            <td>{{ formatTime(item.last_sync_at) }}</td>
            <td class="err-cell" :title="item.last_error || ''">{{ item.last_error || '—' }}</td>
            <td>
              <button class="link-btn" @click="openEdit(item)">编辑</button>
              <button class="link-btn" :disabled="item.status === 'running'" @click="toggleSchedule(item)">
                {{ item.sync_mode === 'schedule' ? '关闭定时' : '开启定时' }}
              </button>
              <button class="link-btn" :disabled="item.status === 'running'" @click="syncNow(item)">
                {{ item.status === 'running' ? '同步中…' : '立即同步' }}
              </button>
              <button class="link-btn" @click="showLogs(item)">同步记录</button>
              <button class="link-btn danger-link" :disabled="item.status === 'running'" @click="askDelete(item)">
                删除
              </button>
            </td>
          </tr>
          <tr v-if="filteredItems.length === 0">
            <td colspan="9" class="empty">暂无数据源</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 新增 / 编辑数据源 -->
    <div v-if="formVisible" class="modal-mask" @click.self="closeForm">
      <div class="modal-box form-modal" role="dialog" aria-modal="true" :aria-label="editing ? '编辑数据源' : '新增数据源'">
        <div class="modal-head">
          {{ editing ? '编辑数据源' : '新增数据源' }}
          <button class="close-x" aria-label="关闭" @click="closeForm">×</button>
        </div>
        <form class="modal-body" @submit.prevent="submitForm">
          <div class="form-grid">
            <label class="field">
              <span>类型</span>
              <select v-model="form.type" :disabled="!!editing" @change="onTypeChange">
                <option v-for="t in sourceTypes" :key="t.value" :value="t.value">{{ t.label }}</option>
              </select>
            </label>
            <label class="field">
              <span>名称</span>
              <input v-model="form.name" type="text" required placeholder="给数据源起个名字" />
            </label>
            <label class="field">
              <span>同步方式</span>
              <select v-model="form.sync_mode">
                <option value="manual">手动</option>
                <option value="schedule">定时</option>
              </select>
            </label>
            <label class="field">
              <span>可见范围</span>
              <select v-model="form.visibility">
                <option value="department">本部门</option>
                <option value="global">全局</option>
              </select>
            </label>
          </div>

          <div class="config-section">
            <h3>连接配置</h3>
            <p v-if="form.type === 'web'" class="config-hint">只允许 http/https 公网地址，禁止内网与保留地址；每行一个网址。</p>
            <p v-else-if="form.type === 'db'" class="config-hint">请使用只读账号，仅允许查询语句；填「表/视图」或「只读 SQL」其一。</p>
            <p v-else-if="form.type === 'api'" class="config-hint">「字段路径」用点号分隔，如 data.items；「正文字段」指定响应中取文本的键。</p>
            <p v-else-if="form.type === 'ftp'" class="config-hint">按目录拉取支持的文件，密钥支持环境变量名（如 FTP_PASSWORD）。</p>

            <!-- 网页 -->
            <template v-if="form.type === 'web'">
              <label class="field">
                <span>网址列表（每行一个）</span>
                <textarea v-model="config.urlsText" rows="4" placeholder="https://example.com/page"></textarea>
              </label>
              <label class="field">
                <span>请求头 Authorization（密钥，可选）</span>
                <input v-model="config.authorization" type="password" autocomplete="new-password" placeholder="已配置则留空不修改，如 Bearer ${MY_TOKEN}" />
              </label>
            </template>

            <!-- FTP -->
            <template v-else-if="form.type === 'ftp'">
              <div class="form-grid">
                <label class="field"><span>主机</span><input v-model="config.host" type="text" placeholder="ftp.example.com" /></label>
                <label class="field"><span>端口</span><input v-model="config.port" type="number" min="1" placeholder="21" /></label>
                <label class="field"><span>目录</span><input v-model="config.directory" type="text" placeholder="/docs" /></label>
                <label class="field"><span>账号</span><input v-model="config.username" type="text" placeholder="只读账号" /></label>
                <label class="field"><span>密码（留空不修改）</span><input v-model="config.password" type="password" autocomplete="new-password" placeholder="已配置则留空不修改" /></label>
                <label class="field"><span>密码环境变量名（可选）</span><input v-model="config.password_env" type="text" placeholder="FTP_PASSWORD" /></label>
              </div>
            </template>

            <!-- 数据库 -->
            <template v-else-if="form.type === 'db'">
              <label class="field"><span>连接串 DSN（与分项二选一）</span><input v-model="config.dsn" type="text" placeholder="postgresql://user:pass@host:5432/db" /></label>
              <div class="form-grid">
                <label class="field"><span>主机</span><input v-model="config.host" type="text" placeholder="db.example.com" /></label>
                <label class="field"><span>端口</span><input v-model="config.port" type="number" min="1" placeholder="5432" /></label>
                <label class="field"><span>数据库</span><input v-model="config.database" type="text" placeholder="rag" /></label>
                <label class="field"><span>只读账号</span><input v-model="config.user" type="text" placeholder="readonly" /></label>
                <label class="field"><span>密码（留空不修改）</span><input v-model="config.password" type="password" autocomplete="new-password" placeholder="已配置则留空不修改" /></label>
                <label class="field"><span>密码环境变量名（可选）</span><input v-model="config.password_env" type="text" placeholder="DB_PASSWORD" /></label>
              </div>
              <label class="field"><span>表 / 视图</span><input v-model="config.table" type="text" placeholder="public.employees" /></label>
              <label class="field"><span>只读 SQL（与表二选一）</span><textarea v-model="config.query" rows="3" placeholder="SELECT id, name FROM employees"></textarea></label>
            </template>

            <!-- API -->
            <template v-else-if="form.type === 'api'">
              <div class="form-grid">
                <label class="field"><span>接口地址</span><input v-model="config.url" type="text" placeholder="https://api.example.com/policies" /></label>
                <label class="field">
                  <span>方法</span>
                  <select v-model="config.method">
                    <option value="GET">GET</option>
                    <option value="POST">POST</option>
                  </select>
                </label>
              </div>
              <label class="field"><span>请求头 Authorization（密钥，可选）</span><input v-model="config.authorization" type="password" autocomplete="new-password" placeholder="已配置则留空不修改" /></label>
              <div class="form-grid">
                <label class="field"><span>列表字段路径</span><input v-model="config.items_path" type="text" placeholder="data.items" /></label>
                <label class="field"><span>正文字段</span><input v-model="config.text_field" type="text" placeholder="content" /></label>
                <label class="field"><span>地址字段（可选，用于去重）</span><input v-model="config.url_field" type="text" placeholder="url" /></label>
                <label class="field"><span>分页参数名（可选）</span><input v-model="config.pagination_param" type="text" placeholder="page" /></label>
              </div>
            </template>

            <!-- 本地 -->
            <template v-else-if="form.type === 'local'">
              <label class="field"><span>本地目录 / 路径</span><input v-model="config.directory" type="text" placeholder="挂载的本地目录" /></label>
            </template>
          </div>

          <div v-if="formError" class="admin-error">{{ formError }}</div>
          <div class="modal-foot">
            <button type="button" class="ghost-btn" @click="closeForm">取消</button>
            <button type="submit" class="primary-btn" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
          </div>
        </form>
      </div>
    </div>

    <!-- 同步记录 -->
    <div v-if="logTarget" class="modal-mask" @click.self="logTarget = null">
      <div class="modal-box log-modal" role="dialog" aria-modal="true" :aria-label="`同步记录：${logTarget.name}`">
        <div class="modal-head">
          同步记录 · {{ logTarget.name }}
          <button class="close-x" aria-label="关闭" @click="logTarget = null">×</button>
        </div>
        <div class="modal-body">
          <div v-if="logLoading" class="admin-state">加载中…</div>
          <div v-else-if="logError" class="admin-error">{{ logError }}</div>
          <div v-else-if="!logs.length" class="admin-state">暂无同步记录</div>
          <div v-else class="log-list">
            <div v-for="log in logs" :key="log.id" class="log-item">
              <div class="log-row">
                <span class="badge" :class="statusClass(log.status)">{{ statusText(log.status) }}</span>
                <span>拉取 {{ log.fetched ?? 0 }} · 成功 {{ log.success_count ?? 0 }} · 失败 {{ log.fail_count ?? 0 }}</span>
              </div>
              <div class="log-time">开始 {{ formatTime(log.started_at) }} · 结束 {{ formatTime(log.finished_at) }}</div>
              <div v-if="log.error" class="log-error">失败原因：{{ log.error }}</div>
            </div>
          </div>
        </div>
        <div class="modal-foot">
          <button class="ghost-btn" @click="logTarget = null">关闭</button>
        </div>
      </div>
    </div>

    <!-- 删除确认 -->
    <div v-if="deleteTarget" class="modal-mask" @click.self="deleteTarget = null">
      <div class="modal-box" role="dialog" aria-modal="true" aria-label="确认删除数据源">
        <div class="modal-head">⚠️ 确认删除</div>
        <div class="modal-body">
          <p>确定要删除数据源「{{ deleteTarget.name }}」？</p>
          <p class="modal-warn">删除后不再从该来源同步，已入库文档保留在知识库中。</p>
        </div>
        <div class="modal-foot">
          <button class="ghost-btn" @click="deleteTarget = null">取消</button>
          <button class="danger-btn" :disabled="deleting" @click="confirmDelete">
            {{ deleting ? '删除中…' : '确认删除' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import AdminNav from '../components/AdminNav.vue'
import { api, getErrorMessage, mock, USE_MOCK } from '../api/knowledge'

const sourceTypes = [
  { value: 'web', label: '网页' },
  { value: 'ftp', label: 'FTP' },
  { value: 'db', label: '数据库' },
  { value: 'api', label: 'API' },
  { value: 'local', label: '本地' }
]

const filters = reactive({ type: '' })
const items = ref([])
const loading = ref(false)
const error = ref('')

const filteredItems = computed(() =>
  filters.type ? items.value.filter((s) => s.type === filters.type) : items.value
)

function typeLabel(type) {
  return sourceTypes.find((t) => t.value === type)?.label || type || '—'
}
function statusText(status) {
  const map = { idle: '空闲', running: '同步中', success: '成功', failed: '失败' }
  return map[status] || status || '—'
}
function statusClass(status) {
  if (status === 'success') return 'ok'
  if (status === 'failed') return 'fail'
  if (status === 'running') return 'warn'
  return ''
}
function formatTime(value) {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString('zh-CN', { hour12: false })
}

const SECRET_KEYS = ['password', 'authorization', 'token', 'api_key', 'secret']
function isSecret(key) {
  return SECRET_KEYS.some((k) => key.toLowerCase() === k)
}

async function loadSources() {
  loading.value = true
  error.value = ''
  try {
    const res = USE_MOCK ? await mock.getSources() : await api.getSources()
    items.value = res.items ?? []
  } catch (err) {
    error.value = getErrorMessage(err, '数据源列表加载失败')
  } finally {
    loading.value = false
  }
}

// ===== 新增 / 编辑 =====
const formVisible = ref(false)
const editing = ref(null)
const saving = ref(false)
const formError = ref('')
const form = reactive({ type: 'web', name: '', sync_mode: 'manual', visibility: 'department' })
const config = reactive({
  urlsText: '', authorization: '',
  host: '', port: '', directory: '', username: '', password: '', password_env: '',
  dsn: '', database: '', user: '', table: '', query: '',
  url: '', method: 'GET', items_path: '', text_field: '', url_field: '', pagination_param: ''
})
const CONFIG_FIELDS = Object.keys(config)

function resetConfig() {
  CONFIG_FIELDS.forEach((key) => {
    config[key] = key === 'method' ? 'GET' : ''
  })
}

function fillConfigFromSource(source) {
  resetConfig()
  const raw = source?.config || {}
  config.urlsText = Array.isArray(raw.urls) ? raw.urls.join('\n') : raw.url || ''
  config.authorization = raw.headers?.Authorization || ''
  config.host = raw.host || ''
  config.port = raw.port ?? ''
  config.directory = raw.directory || ''
  config.username = raw.username || ''
  // 敏感字段后端打码为 ***，不回显明文；留空即代表不修改
  config.password = ''
  config.password_env = raw.password_env || ''
  config.dsn = raw.dsn || ''
  config.database = raw.database || ''
  config.user = raw.user || ''
  config.table = raw.table || raw.view || ''
  config.query = raw.query || ''
  config.url = raw.url || ''
  config.method = raw.method || 'GET'
  config.items_path = raw.items_path || ''
  config.text_field = raw.text_field || ''
  config.url_field = raw.url_field || ''
  config.pagination_param = raw.pagination?.param || ''
}

function openCreate() {
  editing.value = null
  form.type = 'web'
  form.name = ''
  form.sync_mode = 'manual'
  form.visibility = 'department'
  resetConfig()
  formError.value = ''
  formVisible.value = true
}

function openEdit(item) {
  editing.value = item
  form.type = item.type
  form.name = item.name
  form.sync_mode = item.sync_mode || 'manual'
  form.visibility = item.visibility || 'department'
  fillConfigFromSource(item)
  formError.value = ''
  formVisible.value = true
}

function onTypeChange() {
  resetConfig()
}

function closeForm() {
  formVisible.value = false
  editing.value = null
}

function buildConfig() {
  const cfg = {}
  const set = (key, value) => {
    if (value !== '' && value != null) cfg[key] = value
  }
  // 保留编辑时未改动的打码敏感字段（***），不向后端发送明文
  const original = editing.value?.config || {}
  Object.keys(original).forEach((key) => {
    if (isSecret(key) && original[key] === '***') cfg[key] = '***'
  })

  if (form.type === 'web') {
    const urls = String(config.urlsText || '')
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
    if (urls.length) cfg.urls = urls
    if (config.authorization) cfg.headers = { Authorization: config.authorization }
  } else if (form.type === 'ftp') {
    set('host', config.host)
    set('port', config.port ? Number(config.port) : '')
    set('directory', config.directory)
    set('username', config.username)
    set('password', config.password)
    set('password_env', config.password_env)
  } else if (form.type === 'db') {
    set('dsn', config.dsn)
    set('host', config.host)
    set('port', config.port ? Number(config.port) : '')
    set('database', config.database)
    set('user', config.user)
    set('password', config.password)
    set('password_env', config.password_env)
    set('table', config.table)
    set('query', config.query)
  } else if (form.type === 'api') {
    set('url', config.url)
    set('method', config.method)
    if (config.authorization) cfg.headers = { Authorization: config.authorization }
    set('items_path', config.items_path)
    set('text_field', config.text_field)
    set('url_field', config.url_field)
    if (config.pagination_param) cfg.pagination = { param: config.pagination_param }
  } else if (form.type === 'local') {
    set('directory', config.directory)
  }
  return cfg
}

async function submitForm() {
  if (!String(form.name || '').trim()) {
    formError.value = '请填写数据源名称'
    return
  }
  saving.value = true
  formError.value = ''
  try {
    const payload = {
      type: form.type,
      name: String(form.name).trim(),
      config: buildConfig(),
      sync_mode: form.sync_mode,
      visibility: form.visibility
    }
    if (editing.value) {
      const updatePayload = {
        name: payload.name,
        config: payload.config,
        sync_mode: payload.sync_mode,
        visibility: payload.visibility
      }
      if (USE_MOCK) await mock.updateSource(editing.value.id, updatePayload)
      else await api.updateSource(editing.value.id, updatePayload)
    } else {
      if (USE_MOCK) await mock.createSource(payload)
      else await api.createSource(payload)
    }
    closeForm()
    await loadSources()
  } catch (err) {
    formError.value = getErrorMessage(err, '保存失败')
  } finally {
    saving.value = false
  }
}

// ===== 启停（同步方式切换）/ 立即同步 =====
async function toggleSchedule(item) {
  error.value = ''
  const nextMode = item.sync_mode === 'schedule' ? 'manual' : 'schedule'
  try {
    if (USE_MOCK) await mock.updateSource(item.id, { sync_mode: nextMode })
    else await api.updateSource(item.id, { sync_mode: nextMode })
    await loadSources()
  } catch (err) {
    error.value = getErrorMessage(err, '切换同步方式失败')
  }
}

async function syncNow(item) {
  error.value = ''
  try {
    if (USE_MOCK) await mock.syncSource(item.id)
    else await api.syncSource(item.id)
    await loadSources()
    await showLogs(item)
  } catch (err) {
    error.value = getErrorMessage(err, '触发同步失败')
  }
}

// ===== 同步记录 =====
const logTarget = ref(null)
const logs = ref([])
const logLoading = ref(false)
const logError = ref('')

async function showLogs(item) {
  logTarget.value = item
  logs.value = []
  logError.value = ''
  logLoading.value = true
  try {
    const res = USE_MOCK
      ? await mock.getSourceLogs(item.id)
      : await api.getSourceLogs(item.id)
    logs.value = res.items ?? []
  } catch (err) {
    logError.value = getErrorMessage(err, '同步记录加载失败')
  } finally {
    logLoading.value = false
  }
}

// ===== 删除 =====
const deleteTarget = ref(null)
const deleting = ref(false)
function askDelete(item) {
  deleteTarget.value = item
  error.value = ''
}
async function confirmDelete() {
  const target = deleteTarget.value
  if (!target) return
  deleting.value = true
  error.value = ''
  try {
    if (USE_MOCK) await mock.deleteSource(target.id)
    else await api.deleteSource(target.id)
    deleteTarget.value = null
    if (logTarget.value?.id === target.id) logTarget.value = null
    await loadSources()
  } catch (err) {
    error.value = getErrorMessage(err, '删除失败')
  } finally {
    deleting.value = false
  }
}

onMounted(loadSources)
</script>

<style src="./admin-shared.css"></style>

<style scoped>
.type-badge {
  color: #1d4ed8;
  background: #eff6ff;
}
.badge.fail {
  color: #dc2626;
  background: #fee2e2;
}
.badge.warn {
  color: #b45309;
  background: #fef3c7;
}
.err-cell {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  color: #dc2626;
}
.danger-link {
  color: #dc2626;
}
.danger-link:hover {
  text-decoration: underline;
}
.filters select {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 14px;
  background: #fff;
}
.modal-mask {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 120;
}
.modal-box {
  width: 420px;
  max-width: calc(100vw - 32px);
  max-height: calc(100vh - 48px);
  overflow-y: auto;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2);
}
.form-modal {
  width: 640px;
}
.log-modal {
  width: 560px;
}
.modal-head {
  padding: 16px 20px;
  font-weight: 600;
  font-size: 16px;
  border-bottom: 1px solid #eef1f6;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.close-x {
  border: none;
  background: none;
  font-size: 20px;
  line-height: 1;
  color: #94a3b8;
  cursor: pointer;
}
.modal-body {
  padding: 20px;
  font-size: 14px;
  color: #334155;
  line-height: 1.7;
}
.modal-warn {
  margin-top: 6px;
  color: #dc2626;
  font-size: 13px;
}
.modal-foot {
  padding: 14px 20px;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  border-top: 1px solid #eef1f6;
}
.danger-btn {
  border: none;
  background: #dc2626;
  color: #fff;
  border-radius: 10px;
  padding: 9px 14px;
  font-size: 14px;
  cursor: pointer;
}
.danger-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 12px;
}
.field > span {
  font-size: 13px;
  color: #475569;
  font-weight: 500;
}
.field input,
.field select,
.field textarea {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 14px;
  background: #fff;
  outline: none;
  font-family: inherit;
}
.field input:focus,
.field select:focus,
.field textarea:focus {
  border-color: #2563eb;
}
.field input:disabled {
  background: #f1f5f9;
  color: #64748b;
}
.config-section {
  margin-top: 8px;
  padding-top: 12px;
  border-top: 1px solid #eef1f6;
}
.config-section h3 {
  font-size: 14px;
  margin: 0 0 4px;
}
.config-hint {
  font-size: 12px;
  color: #94a3b8;
  margin: 0 0 12px;
}
.log-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.log-item {
  border: 1px solid #eef1f6;
  border-radius: 10px;
  padding: 10px 14px;
  background: #f8fafc;
}
.log-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
}
.log-time {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 4px;
}
.log-error {
  font-size: 12px;
  color: #dc2626;
  margin-top: 4px;
}
@media (max-width: 640px) {
  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
