<template>
  <div class="audit-page">
    <header class="audit-header">
      <div>
        <h1>审计管理</h1>
        <p>问答记录查询与导出</p>
      </div>
    </header>

    <AdminNav />

    <div v-if="!isAdmin" class="audit-error">无管理员权限，无法查看审计记录</div>
    <template v-else>
    <form class="filters" @submit.prevent="applyFilters">
      <input v-model="filters.username" type="text" placeholder="用户名" aria-label="用户名" />
      <input
        v-model="filters.department_id"
        type="number"
        min="1"
        placeholder="部门 ID"
        aria-label="部门 ID"
      />
      <select v-model="filters.is_refusal" aria-label="是否拒答">
        <option value="">全部（拒答）</option>
        <option value="true">仅拒答</option>
        <option value="false">仅非拒答</option>
      </select>
      <input v-model="filters.start_time" type="datetime-local" aria-label="开始时间" title="开始时间" />
      <input v-model="filters.end_time" type="datetime-local" aria-label="结束时间" title="结束时间" />
      <button type="submit" class="primary-btn">查询</button>
      <button type="button" class="ghost-btn" @click="exportCsv">导出 CSV</button>
    </form>

    <div v-if="error" class="audit-error">{{ error }}</div>
    <div v-else-if="loading" class="audit-state">加载中…</div>
    <template v-else>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>用户名</th>
              <th>部门 ID</th>
              <th>问题</th>
              <th>回答</th>
              <th>拒答</th>
              <th>注入标记</th>
              <th>时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in data.items" :key="item.id">
              <td>{{ item.id }}</td>
              <td>{{ item.username }}</td>
              <td>{{ item.department_id }}</td>
              <td class="ellipsis" :title="item.question">{{ item.question }}</td>
              <td class="ellipsis" :title="item.answer">{{ item.answer }}</td>
              <td>{{ item.is_refusal ? '是' : '否' }}</td>
              <td>
                <span v-if="item.injection_flag" class="badge warn">可疑</span>
                <span v-else class="badge ok">正常</span>
              </td>
              <td>{{ item.created_at }}</td>
              <td><button class="link-btn" @click="viewDetail(item.id)">详情</button></td>
            </tr>
            <tr v-if="data.items.length === 0">
              <td colspan="9" class="empty">暂无审计记录</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="pager">
        <button :disabled="data.page <= 1" @click="changePage(-1)">上一页</button>
        <span>第 {{ data.page }} / {{ totalPages }} 页 · 共 {{ data.total }} 条</span>
        <button :disabled="data.page >= totalPages" @click="changePage(1)">下一页</button>
      </div>
    </template>

    <div v-if="detail" class="detail-card">
      <div class="detail-head">
        <h2>审计详情 #{{ detail.id }}</h2>
        <button class="link-btn" @click="detail = null">关闭</button>
      </div>
      <p><strong>用户：</strong>{{ detail.username }}（部门 {{ detail.department_id }}）</p>
      <p><strong>问题：</strong>{{ detail.question }}</p>
      <p><strong>回答：</strong>{{ detail.answer }}</p>
      <p><strong>是否拒答：</strong>{{ detail.is_refusal ? '是' : '否' }}</p>
      <p>
        <strong>注入标记：</strong>
        <span v-if="detail.injection_flag" class="badge warn">可疑（injection_flag=true）</span>
        <span v-else class="badge ok">正常</span>
      </p>
      <p><strong>时间：</strong>{{ detail.created_at }}</p>
      <p v-if="detail.latency_ms != null"><strong>耗时：</strong>{{ detail.latency_ms }} ms</p>
      <p v-if="detail.model_name"><strong>模型名：</strong>{{ detail.model_name }}</p>
      <p v-if="detail.config_version"><strong>配置版本：</strong>{{ detail.config_version }}</p>
      <p v-if="detail.filter_condition"><strong>筛选条件：</strong>{{ formatCondition(detail.filter_condition) }}</p>
      <div v-if="detail.recalled_chunks?.length" class="chunks">
        <strong>召回片段：</strong>
        <div v-for="(chunk, i) in detail.recalled_chunks" :key="i" class="chunk-item">
          <span class="chunk-file">{{ chunk.filename || '—' }}</span>
          <span>片段 {{ chunk.chunk_index }}</span>
          <span>分数 {{ formatScore(chunk.score) }}</span>
          <span v-if="chunk.injection_suspected" class="badge warn">可疑</span>
          <span class="chunk-text">{{ chunk.text }}</span>
        </div>
      </div>
    </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import AdminNav from '../components/AdminNav.vue'
import { api, getErrorMessage, mock, USE_MOCK } from '../api/knowledge'
import { useAuth } from '../composables/useAuth'

const { isAdmin } = useAuth()

function formatScore(score) {
  return typeof score === 'number' ? score.toFixed(4) : '—'
}
function formatCondition(condition) {
  return typeof condition === 'string' ? condition : JSON.stringify(condition)
}
const filters = reactive({
  username: '',
  department_id: '',
  is_refusal: '',
  start_time: '',
  end_time: '',
  page: 1,
  page_size: 20
})
const data = reactive({ total: 0, page: 1, page_size: 20, items: [] })
const detail = ref(null)
const error = ref('')
const loading = ref(false)

const totalPages = computed(() => Math.max(1, Math.ceil(data.total / data.page_size)))

// 只把非空筛选条件发给后端，避免把空字符串当成 department_id 等参数触发 422
function listParams(withPaging = true) {
  const params = {}
  if (String(filters.username).trim()) params.username = String(filters.username).trim()
  if (filters.department_id !== '' && filters.department_id != null) {
    params.department_id = filters.department_id
  }
  if (filters.is_refusal !== '') params.is_refusal = filters.is_refusal
  // datetime-local 无时区，转成带时区的 ISO 字符串，便于后端与 UTC 时间比较
  if (filters.start_time) params.start_time = new Date(filters.start_time).toISOString()
  if (filters.end_time) params.end_time = new Date(filters.end_time).toISOString()
  if (withPaging) {
    params.page = filters.page
    params.page_size = filters.page_size
  }
  return params
}

// 点「查询」时把页码重置为第 1 页，避免筛选后停在空页
function applyFilters() {
  filters.page = 1
  loadAudits()
}

async function loadAudits() {
  loading.value = true
  error.value = ''
  try {
    const res = USE_MOCK ? await mock.getAudits(listParams()) : await api.getAudits(listParams())
    data.total = res.total ?? 0
    data.page = res.page ?? filters.page
    data.page_size = res.page_size ?? filters.page_size
    data.items = res.items ?? []
  } catch (err) {
    console.error(err)
    error.value = getErrorMessage(err, '审计列表加载失败')
  } finally {
    loading.value = false
  }
}

async function viewDetail(id) {
  error.value = ''
  try {
    detail.value = USE_MOCK ? await mock.getAuditDetail(id) : await api.getAuditDetail(id)
  } catch (err) {
    console.error(err)
    error.value = getErrorMessage(err, '审计详情加载失败')
  }
}

async function exportCsv() {
  error.value = ''
  try {
    const blob = USE_MOCK
      ? await mock.exportAudits(listParams(false))
      : await api.exportAudits(listParams(false))
    const tempUrl = URL.createObjectURL(blob)
    const aTag = document.createElement('a')
    aTag.href = tempUrl
    aTag.download = 'audits.csv'
    document.body.appendChild(aTag)
    aTag.click()
    document.body.removeChild(aTag)
    URL.revokeObjectURL(tempUrl)
  } catch (err) {
    console.error(err)
    error.value = getErrorMessage(err, '审计导出失败')
  }
}

function changePage(delta) {
  filters.page = Math.min(totalPages.value, Math.max(1, filters.page + delta))
  loadAudits()
}

onMounted(() => {
  if (isAdmin.value) loadAudits()
})
</script>

<style scoped>
.audit-page {
  width: 100%;
  height: 100%;
  overflow-y: auto;
  padding: 28px 32px;
  background: #f7f8fb;
}
.audit-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}
.audit-header h1 {
  font-size: 22px;
  color: #0f172a;
  margin: 0;
}
.audit-header p {
  margin: 4px 0 0;
  font-size: 13px;
  color: #94a3b8;
}
.back-btn,
.ghost-btn,
.primary-btn,
.link-btn {
  border-radius: 10px;
  cursor: pointer;
  font-size: 14px;
  padding: 9px 14px;
}
.back-btn,
.ghost-btn {
  border: 1px solid #e2e8f0;
  background: #fff;
  color: #334155;
}
.primary-btn {
  border: none;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
}
.link-btn {
  border: none;
  background: none;
  color: #2563eb;
  padding: 2px 4px;
}
.filters {
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
}
.filters input,
.filters select {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 14px;
  background: #fff;
}
.audit-error {
  background: #fef2f2;
  color: #dc2626;
  border-radius: 10px;
  padding: 12px 16px;
  font-size: 14px;
}
.audit-state {
  color: #94a3b8;
  font-size: 14px;
}
.table-wrap {
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 16px;
  overflow-x: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
th,
td {
  padding: 12px 14px;
  text-align: left;
  border-bottom: 1px solid #eef1f6;
  white-space: nowrap;
}
th {
  background: #f8fafc;
  color: #64748b;
}
.ellipsis {
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.empty {
  text-align: center;
  color: #94a3b8;
  padding: 32px;
}
.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  margin-top: 18px;
  font-size: 13px;
  color: #64748b;
}
.pager button {
  border: 1px solid #e2e8f0;
  background: #fff;
  border-radius: 8px;
  padding: 6px 12px;
  cursor: pointer;
}
.pager button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.detail-card {
  margin-top: 22px;
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 16px;
  padding: 20px 24px;
  font-size: 14px;
}
.detail-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.detail-head h2 {
  font-size: 16px;
  margin: 0 0 12px;
}
.badge {
  display: inline-block;
  font-size: 11px;
  line-height: 1;
  padding: 3px 7px;
  border-radius: 6px;
}
.badge.warn {
  color: #b45309;
  background: #fef3c7;
}
.badge.ok {
  color: #047857;
  background: #d1fae5;
}
.chunks {
  margin-top: 12px;
}
.chunk-item {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 10px;
  margin-top: 6px;
  border-radius: 8px;
  background: #f8fafc;
  font-size: 12px;
  color: #64748b;
}
.chunk-file {
  color: #334155;
  font-weight: 600;
}
.chunk-text {
  flex: 1;
  min-width: 200px;
  color: #475569;
}
@media (max-width: 700px) {
  .audit-page {
    padding: 18px 14px;
  }
  .filters {
    flex-wrap: wrap;
  }
}
</style>
