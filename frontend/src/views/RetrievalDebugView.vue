<template>
  <div class="admin-page">
    <header class="admin-header">
      <div>
        <h1>测试提问看召回</h1>
        <p>只检索命中片段，不调用大模型、不产生问答记录</p>
      </div>
    </header>

    <AdminNav />

    <form class="filters" @submit.prevent="runDebug">
      <input
        v-model="question"
        type="text"
        class="question-input"
        placeholder="输入要测试的问题"
        aria-label="问题"
      />
      <label class="topk-label">
        top_k
        <input v-model.number="topK" type="number" min="1" max="20" aria-label="top_k" />
      </label>
      <label class="topk-label">
        部门
        <select v-model="departmentId" aria-label="部门">
          <option :value="null">本部门（默认）</option>
          <option v-for="dept in departments" :key="dept.id" :value="dept.id">
            {{ dept.name }}
          </option>
        </select>
      </label>
      <label class="topk-label">
        模式
        <select v-model="retrievalMode" aria-label="检索模式">
          <option value="rag">RAG</option>
          <option value="graphrag">GraphRAG</option>
        </select>
      </label>
      <button type="submit" class="primary-btn" :disabled="loading">
        {{ loading ? '检索中…' : '测试检索' }}
      </button>
    </form>

    <div v-if="error" class="admin-error">{{ error }}</div>
    <div v-else-if="loading" class="admin-state">检索中…</div>
    <template v-else-if="result">
      <div class="meta">
        问题：{{ result.question }} · top_k={{ result.top_k }} · 模式={{ result.retrieval_mode || 'rag' }}
        <template v-if="result.retrieval_mode !== 'graphrag'"> · 阈值={{ result.score_threshold }}</template>
        · 命中 {{ result.hits.length }} 个片段
      </div>
      <div v-if="result.retrieval_mode === 'graphrag'" class="graph-result">
        <div class="graph-block">
          <strong>命中节点（{{ result.graph_hits?.nodes?.length || 0 }}）：</strong>
          <span class="graph-chip" v-for="n in result.graph_hits?.nodes || []" :key="n.id">
            {{ n.name }}（{{ n.entity_type }}）
          </span>
        </div>
        <div class="graph-block" v-if="result.graph_hits?.relations?.length">
          <strong>关系路径（{{ result.graph_hits.relations.length }}）：</strong>
          <span class="graph-chip" v-for="(r, i) in result.graph_hits.relations" :key="i">
            {{ r.from }} —[{{ r.relation_type }}]→ {{ r.to }}
          </span>
        </div>
        <div v-if="!result.graph_hits?.nodes?.length" class="empty">未命中任何图谱节点</div>
      </div>
      <div class="table-wrap" v-else>
        <table>
          <thead>
            <tr>
              <th>文件名</th>
              <th>来源类型</th>
              <th>来源地址</th>
              <th>片段号</th>
              <th>页码 / 时间戳</th>
              <th>分数</th>
              <th>低于阈值</th>
              <th>可疑</th>
              <th>检索来源</th>
              <th>片段正文</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(hit, i) in result.hits" :key="i">
              <td class="ellipsis" :title="hit.filename">{{ hit.filename || '—' }}</td>
              <td>{{ sourceTypeLabel(hit.source_type) }}</td>
              <td class="ellipsis" :title="hit.source_url || hit.source_path || ''">
                {{ hit.source_url || hit.source_path || '—' }}
              </td>
              <td>{{ hit.chunk_index }}</td>
              <td>{{ formatLocation(hit) }}</td>
              <td>{{ formatScore(hit.score) }}</td>
              <td>
                <span v-if="hit.below_threshold" class="badge warn">低于阈值</span>
                <span v-else class="badge ok">达标</span>
              </td>
              <td>
                <span v-if="hit.injection_suspected" class="badge warn">可疑</span>
                <span v-else class="badge ok">正常</span>
              </td>
              <td>{{ hit.source || '—' }}</td>
              <td class="hit-text" :title="hit.text">{{ hit.text || '—' }}</td>
            </tr>
            <tr v-if="result.hits.length === 0">
              <td colspan="10" class="empty">未命中任何片段</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <div v-else class="admin-state">输入问题并点击「测试检索」查看召回明细</div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import AdminNav from '../components/AdminNav.vue'
import {
  api,
  DEFAULT_TOP_K,
  formatTimestamp,
  getErrorMessage,
  mock,
  USE_MOCK,
  sourceTypeLabel
} from '../api/knowledge'

const question = ref('')
const topK = ref(DEFAULT_TOP_K)
const departmentId = ref(null)
const retrievalMode = ref('rag')
const departments = ref([])
const result = ref(null)
const error = ref('')
const loading = ref(false)

function formatScore(score) {
  return typeof score === 'number' ? score.toFixed(4) : '—'
}

function formatLocation(hit) {
  const parts = []
  if (hit.page) parts.push(`第 ${hit.page} 页`)
  if (hit.chapter) parts.push(hit.chapter)
  const ts = formatTimestamp(hit.timestamp ?? hit.frame_pos)
  if (ts) parts.push(`第 ${ts} 秒`)
  return parts.length ? parts.join(' · ') : '—'
}

async function runDebug() {
  if (!question.value.trim()) {
    error.value = '请输入问题'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const payload = { question: question.value.trim(), top_k: topK.value, retrieval_mode: retrievalMode.value }
    if (departmentId.value != null) payload.department_id = departmentId.value
    result.value = USE_MOCK
      ? await mock.debugRetrieval(payload)
      : await api.debugRetrieval(payload)
  } catch (err) {
    result.value = null
    error.value = getErrorMessage(err, '检索调试失败')
  } finally {
    loading.value = false
  }
}

async function loadDepartments() {
  try {
    const res = USE_MOCK ? await mock.getDepartments() : await api.getDepartments()
    departments.value = res.items ?? []
  } catch (err) {
    console.error(err)
  }
}

onMounted(() => {
  loadDepartments()
  if (question.value.trim()) runDebug()
})
</script>

<style src="./admin-shared.css"></style>

<style scoped>
.question-input {
  flex: 1;
  min-width: 220px;
}
.topk-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #64748b;
}
.topk-label input,
.topk-label select {
  width: 72px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 10px;
  font-size: 14px;
  background: #fff;
}
.topk-label select {
  width: auto;
  min-width: 110px;
}
.meta {
  margin-bottom: 14px;
  font-size: 13px;
  color: #475569;
}
.hit-text {
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #475569;
}
.graph-result {
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 16px;
  padding: 16px 20px;
  margin-bottom: 16px;
  font-size: 13px;
}
.graph-block {
  margin-bottom: 10px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.graph-block:last-child {
  margin-bottom: 0;
}
.graph-chip {
  display: inline-block;
  background: #eff6ff;
  border: 1px solid #dbeafe;
  color: #1e40af;
  border-radius: 6px;
  padding: 3px 8px;
  font-size: 12px;
}
</style>
