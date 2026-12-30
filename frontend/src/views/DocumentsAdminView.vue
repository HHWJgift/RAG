<template>
  <div class="admin-page">
    <header class="admin-header">
      <div>
        <h1>文档管理</h1>
        <p>全部门文档总览与索引重建</p>
      </div>
    </header>

    <AdminNav />

    <form class="filters" @submit.prevent="applyFilters">
      <input
        v-model="filters.department_id"
        type="number"
        min="1"
        placeholder="部门 ID"
        aria-label="部门 ID"
      />
      <input v-model="filters.keyword" type="text" placeholder="文件名关键词" aria-label="文件名关键词" />
      <button type="submit" class="primary-btn">查询</button>
      <button type="button" class="ghost-btn" :disabled="reindexing" @click="reindex()">
        {{ reindexing ? '重建中…' : '重建全部索引' }}
      </button>
    </form>

    <div v-if="error" class="admin-error">{{ error }}</div>
    <div v-else-if="loading" class="admin-state">加载中…</div>
    <template v-else>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>文件名</th>
              <th>来源类型</th>
              <th>来源地址</th>
              <th>部门</th>
              <th>上传人</th>
              <th>版本</th>
              <th>是否当前</th>
              <th>切片数</th>
              <th>状态</th>
              <th>可疑</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in data.items" :key="item.id">
              <td>{{ item.id }}</td>
              <td class="ellipsis" :title="item.filename">{{ item.filename }}</td>
              <td>{{ sourceTypeLabel(item.source_type) }}</td>
              <td class="ellipsis" :title="item.source_url || item.source_path || ''">
                {{ item.source_url || item.source_path || '—' }}
              </td>
              <td>{{ item.department_name || item.department_id }}</td>
              <td>{{ item.uploader || '—' }}</td>
              <td>v{{ item.version }}</td>
              <td>{{ item.is_current ? '是' : '否' }}</td>
              <td>{{ item.chunk_count }}</td>
              <td>{{ statusText(item.status) }}</td>
              <td>
                <span v-if="item.injection_suspected" class="badge warn">可疑</span>
                <span v-else class="badge ok">正常</span>
              </td>
              <td>
                <button
                  class="link-btn"
                  :disabled="reindexing || restoring"
                  @click="reindex(item.id)"
                >
                  重建索引
                </button>
                <button
                  v-if="!item.is_current"
                  class="link-btn"
                  :disabled="restoring"
                  @click="restore(item)"
                >
                  {{ restoring && restoringId === item.id ? '恢复中…' : '恢复为当前版本' }}
                </button>
                <button
                  class="link-btn danger-link"
                  :disabled="deleting"
                  @click="askDelete(item)"
                >
                  删除
                </button>
              </td>
            </tr>
            <tr v-if="data.items.length === 0">
              <td colspan="12" class="empty">暂无文档</td>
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

    <div v-if="deleteTarget" class="modal-mask" @click.self="deleteTarget = null">
      <div class="modal-box" role="dialog" aria-modal="true" aria-label="确认删除文档">
        <div class="modal-head">⚠️ 确认删除</div>
        <div class="modal-body">
          <p>确定要删除文档「{{ deleteTarget.filename }}」？</p>
          <p class="modal-warn">删除会同时清除知识库向量与全部历史版本，不可恢复。</p>
        </div>
        <div class="modal-foot">
          <button class="ghost-btn" @click="deleteTarget = null">取消</button>
          <button class="danger-btn" :disabled="deleting" @click="confirmDelete">
            {{ deleting ? '删除中…' : '确认删除' }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="reindexResult" class="result-card">
      <div class="detail-head">
        <h2>{{ reindexResult.title || '重建索引结果' }}</h2>
        <button class="link-btn" @click="reindexResult = null">关闭</button>
      </div>
      <p>共 {{ reindexResult.total }} 份，成功 {{ reindexResult.success }} 份，失败 {{ reindexResult.failed }} 份</p>
      <ul>
        <li v-for="(r, i) in reindexResult.results" :key="i">
          {{ r.filename || r.document_id }}：{{ r.status === 'ok' ? `成功，${r.chunks} 个切片` : `失败（${r.error}）` }}
          <span v-if="r.injection_suspected" class="badge warn">可疑</span>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import AdminNav from '../components/AdminNav.vue'
import { api, getErrorMessage, mock, USE_MOCK, sourceTypeLabel } from '../api/knowledge'

const filters = reactive({ department_id: '', keyword: '', page: 1, page_size: 20 })
const data = reactive({ total: 0, page: 1, page_size: 20, items: [] })
const error = ref('')
const loading = ref(false)
const reindexing = ref(false)
const restoring = ref(false)
const restoringId = ref(null)
const reindexResult = ref(null)
const deleteTarget = ref(null)
const deleting = ref(false)

const totalPages = computed(() => Math.max(1, Math.ceil(data.total / data.page_size)))

// 空筛选条件不发给后端，避免 department_id="" 触发 422
function listParams() {
  const params = {
    page: filters.page,
    page_size: filters.page_size
  }
  if (filters.department_id !== '' && filters.department_id != null) {
    params.department_id = filters.department_id
  }
  if (String(filters.keyword).trim()) params.keyword = String(filters.keyword).trim()
  return params
}

// 点「查询」时页码回到第 1 页
function applyFilters() {
  filters.page = 1
  loadDocuments()
}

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
    if (USE_MOCK) await mock.deleteDocument(target.id)
    else await api.deleteDocument(target.id)
    deleteTarget.value = null
    await loadDocuments()
  } catch (err) {
    error.value = getErrorMessage(err, '删除失败')
  } finally {
    deleting.value = false
  }
}

function statusText(status) {
  return status === 'indexed' ? '已索引' : status === 'pending' ? '待处理' : status || '—'
}

async function loadDocuments() {
  loading.value = true
  error.value = ''
  try {
    const res = USE_MOCK
      ? await mock.getAdminDocuments(listParams())
      : await api.getAdminDocuments(listParams())
    data.total = res.total ?? 0
    data.page = res.page ?? filters.page
    data.page_size = res.page_size ?? filters.page_size
    data.items = res.items ?? []
  } catch (err) {
    error.value = getErrorMessage(err, '文档列表加载失败')
  } finally {
    loading.value = false
  }
}

async function reindex(documentId) {
  reindexing.value = true
  error.value = ''
  try {
    const payload = documentId ? { document_id: documentId } : {}
    reindexResult.value = USE_MOCK
      ? await mock.reindex(payload)
      : await api.reindex(payload)
    await loadDocuments()
  } catch (err) {
    error.value = getErrorMessage(err, '重建索引失败')
  } finally {
    reindexing.value = false
  }
}

async function restore(item) {
  restoring.value = true
  restoringId.value = item.id
  error.value = ''
  try {
    const res = USE_MOCK
      ? await mock.restoreDocument(item.id)
      : await api.restoreDocument(item.id)
    reindexResult.value = {
      title: '恢复结果',
      total: 1,
      success: 1,
      failed: 0,
      results: [{
        filename: res.filename || item.filename,
        status: 'ok',
        chunks: res.chunk_count ?? 0,
        injection_suspected: !!res.injection_suspected
      }]
    }
    await loadDocuments()
  } catch (err) {
    error.value = getErrorMessage(err, '恢复失败')
  } finally {
    restoring.value = false
    restoringId.value = null
  }
}

function changePage(delta) {
  filters.page = Math.min(totalPages.value, Math.max(1, filters.page + delta))
  loadDocuments()
}

onMounted(loadDocuments)
</script>

<style src="./admin-shared.css"></style>

<style scoped>
.danger-link {
  color: #dc2626;
}
.danger-link:hover {
  text-decoration: underline;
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
  width: 380px;
  max-width: calc(100vw - 32px);
  background: #fff;
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2);
}
.modal-head {
  padding: 16px 20px;
  font-weight: 600;
  font-size: 16px;
  border-bottom: 1px solid #eef1f6;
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
</style>
