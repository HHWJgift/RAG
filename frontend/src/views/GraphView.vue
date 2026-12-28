<template>
  <div class="admin-page">
    <header class="admin-header">
      <div>
        <h1>知识图谱</h1>
        <p>两套院系应用场景图谱 · 节点与关系总览、文件导入导出</p>
      </div>
    </header>

    <AdminNav />

    <div v-if="error" class="admin-error">{{ error }}</div>
    <div v-if="success" class="success-tip">{{ success }}</div>

    <!-- 场景概览 -->
    <div class="scene-list">
      <div v-for="scene in scenes" :key="scene.id" class="scene-card"
           :class="{ active: filters.scene_id === scene.id }"
           @click="selectScene(scene.id)">
        <div class="scene-name">{{ scene.name }}</div>
        <div class="scene-desc">{{ scene.description }}</div>
        <div class="scene-count">{{ scene.node_count }} 节点 · {{ scene.relation_count }} 关系</div>
      </div>
      <button class="scene-card all-card" :class="{ active: filters.scene_id === '' }" @click="selectScene('')">
        <div class="scene-name">全部场景</div>
        <div class="scene-count">{{ totalNodes }} 节点 · {{ totalRelations }} 关系</div>
      </button>
    </div>

    <!-- 工具栏 -->
    <div class="toolbar">
      <div class="filters">
        <input v-model="filters.keyword" type="text" placeholder="节点名称 / 别名" aria-label="节点关键词" @keyup.enter="applyFilters" />
        <select v-model="filters.entity_type" aria-label="实体类型" @change="applyFilters">
          <option value="">全部类型</option>
          <option v-for="t in entityTypes" :key="t" :value="t">{{ t }}</option>
        </select>
        <button type="button" class="primary-btn" @click="applyFilters">查询</button>
      </div>
      <div class="toolbar-actions">
        <button type="button" class="ghost-btn" @click="downloadTemplate('json')">下载 JSON 模板</button>
        <button type="button" class="ghost-btn" @click="downloadTemplate('csv')">下载 CSV 模板</button>
        <button type="button" class="ghost-btn" :disabled="busy" @click="doExport">导出图谱</button>
        <button type="button" class="primary-btn" :disabled="busy" @click="importVisible = true">导入图谱</button>
      </div>
    </div>

    <!-- 节点表格 -->
    <div v-if="loading" class="admin-state">加载中…</div>
    <template v-else>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>节点名称</th>
              <th>实体类型</th>
              <th>所属场景</th>
              <th>来源文档</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="node in data.items" :key="node.id">
              <td>{{ node.id }}</td>
              <td>{{ node.name }}</td>
              <td>{{ node.entity_type }}</td>
              <td>{{ sceneName(node.scene_id) }}</td>
              <td>{{ node.source_doc || '—' }}</td>
              <td><button class="link-btn" @click="viewNeighbors(node)">1 跳邻居</button></td>
            </tr>
            <tr v-if="data.items.length === 0">
              <td colspan="6" class="empty">暂无节点</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="pager">
        <button :disabled="data.page <= 1" @click="changePage(-1)">上一页</button>
        <span>第 {{ data.page }} / {{ totalPages }} 页 · 共 {{ data.total }} 个节点</span>
        <button :disabled="data.page >= totalPages" @click="changePage(1)">下一页</button>
      </div>
    </template>

    <!-- 1 跳邻居弹窗 -->
    <div v-if="neighborNode" class="modal-mask" @click.self="neighborNode = null">
      <div class="modal-box" role="dialog" aria-modal="true" aria-label="节点 1 跳邻居">
        <div class="modal-head">
          <span>{{ neighborNode.name }}（{{ neighborNode.entity_type }}）· 1 跳邻居</span>
          <button class="link-btn" @click="neighborNode = null">关闭</button>
        </div>
        <div class="modal-body">
          <div v-if="neighborLoading" class="admin-state">加载中…</div>
          <div v-else-if="!neighbors.length" class="admin-state">该节点没有相邻节点</div>
          <div v-for="(item, i) in neighbors" :key="i" class="neighbor-item">
            <span class="neighbor-dir">{{ item.direction === 'out' ? '→' : '←' }}</span>
            <span class="neighbor-rel">{{ item.relation_type }}</span>
            <span class="neighbor-name">{{ item.node.name }}（{{ item.node.entity_type }}）</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 导入弹窗 -->
    <div v-if="importVisible" class="modal-mask" @click.self="importVisible = false">
      <div class="modal-box" role="dialog" aria-modal="true" aria-label="导入图谱">
        <div class="modal-head">
          <span>导入图谱（CSV / JSON）</span>
          <button class="link-btn" @click="importVisible = false">关闭</button>
        </div>
        <div class="modal-body">
          <div class="form-row">
            <label>导入方式</label>
            <select v-model="importMode">
              <option value="append">追加</option>
              <option value="overwrite">覆盖</option>
            </select>
          </div>
          <div class="form-row">
            <label>选择文件</label>
            <input type="file" accept=".json,.csv" @change="onImportFile" />
          </div>
          <div v-if="importResult" class="import-result">
            <p>成功导入 {{ importResult.imported }} 条，失败 {{ importResult.failed }} 条</p>
            <div v-if="importResult.errors?.length" class="import-errors">
              <div v-for="(e, i) in importResult.errors" :key="i">
                第 {{ e.line }} 行：{{ e.reason }}
              </div>
            </div>
          </div>
          <div class="modal-foot">
            <button class="ghost-btn" @click="importVisible = false">关闭</button>
            <button class="primary-btn" :disabled="busy || !importFile" @click="doImport">
              {{ busy ? '导入中…' : '开始导入' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import AdminNav from '../components/AdminNav.vue'
import { api, getErrorMessage, mock, USE_MOCK } from '../api/knowledge'

const scenes = ref([])
const totalNodes = computed(() => scenes.value.reduce((s, x) => s + (x.node_count || 0), 0))
const totalRelations = computed(() => scenes.value.reduce((s, x) => s + (x.relation_count || 0), 0))
const entityTypes = computed(() => [...new Set(scenes.value.flatMap((s) => s.entity_types || []))])

const filters = reactive({ scene_id: '', keyword: '', entity_type: '', page: 1, page_size: 20 })
const data = reactive({ total: 0, page: 1, page_size: 20, items: [] })
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const success = ref('')

const neighborNode = ref(null)
const neighbors = ref([])
const neighborLoading = ref(false)

const importVisible = ref(false)
const importMode = ref('append')
const importFile = ref(null)
const importResult = ref(null)

const totalPages = computed(() => Math.max(1, Math.ceil(data.total / data.page_size)))

function sceneName(id) {
  return scenes.value.find((s) => s.id === id)?.name || id || '—'
}

function selectScene(id) {
  filters.scene_id = id
  applyFilters()
}

function applyFilters() {
  filters.page = 1
  loadNodes()
}

function changePage(delta) {
  filters.page = Math.min(totalPages.value, Math.max(1, filters.page + delta))
  loadNodes()
}

async function loadScenes() {
  try {
    const res = USE_MOCK ? await mock.getGraphScenes() : await api.getGraphScenes()
    scenes.value = (res.items ?? []).map((s) => ({
      ...s,
      entity_types: s.entity_types || ['院系', '专业', '课程', '教师', '制度', '流程', '实验室']
    }))
  } catch (err) {
    error.value = getErrorMessage(err, '场景加载失败')
  }
}

async function loadNodes() {
  loading.value = true
  error.value = ''
  try {
    const params = {
      scene_id: filters.scene_id,
      keyword: filters.keyword,
      entity_type: filters.entity_type,
      page: filters.page,
      page_size: filters.page_size
    }
    const res = USE_MOCK ? await mock.getGraphNodes(params) : await api.getGraphNodes(params)
    data.total = res.total ?? 0
    data.page = res.page ?? filters.page
    data.page_size = res.page_size ?? filters.page_size
    data.items = res.items ?? []
  } catch (err) {
    error.value = getErrorMessage(err, '节点加载失败')
  } finally {
    loading.value = false
  }
}

async function viewNeighbors(node) {
  neighborNode.value = node
  neighbors.value = []
  neighborLoading.value = true
  try {
    const res = USE_MOCK ? await mock.getGraphNodeNeighbors(node.id) : await api.getGraphNodeNeighbors(node.id)
    neighbors.value = res.neighbors ?? []
  } catch (err) {
    error.value = getErrorMessage(err, '邻居加载失败')
  } finally {
    neighborLoading.value = false
  }
}

function onImportFile(e) {
  importFile.value = e.target.files?.[0] || null
  importResult.value = null
}

async function doImport() {
  if (!importFile.value) return
  busy.value = true
  success.value = ''
  error.value = ''
  importResult.value = null
  try {
    const form = new FormData()
    form.append('file', importFile.value)
    const res = USE_MOCK
      ? await mock.importGraph(form, importMode.value)
      : await api.importGraph(form, importMode.value)
    importResult.value = res
    if (!res.failed) {
      success.value = `导入成功，共 ${res.imported} 条`
      importVisible.value = false
    }
    await loadScenes()
    await loadNodes()
  } catch (err) {
    error.value = getErrorMessage(err, '导入失败')
  } finally {
    busy.value = false
  }
}

async function downloadTemplate(kind) {
  try {
    const blob = USE_MOCK ? await mock.getGraphTemplate(kind) : await api.getGraphTemplate(kind)
    triggerDownload(blob, `graph-template.${kind}`)
  } catch (err) {
    error.value = getErrorMessage(err, '模板下载失败')
  }
}

async function doExport() {
  busy.value = true
  try {
    const blob = USE_MOCK ? await mock.exportGraph() : await api.exportGraph()
    triggerDownload(blob, 'graph-export.json')
  } catch (err) {
    error.value = getErrorMessage(err, '导出失败')
  } finally {
    busy.value = false
  }
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

onMounted(() => {
  loadScenes()
  loadNodes()
})
</script>

<style src="./admin-shared.css"></style>

<style scoped>
.scene-list {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 18px;
}
.scene-card {
  flex: 1;
  min-width: 200px;
  text-align: left;
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 14px;
  padding: 14px 16px;
  cursor: pointer;
  transition: all 0.2s;
}
.scene-card:hover {
  border-color: #bfdbfe;
}
.scene-card.active {
  border-color: #2563eb;
  background: #eff6ff;
}
.scene-name {
  font-size: 15px;
  font-weight: 600;
  color: #0f172a;
}
.scene-desc {
  font-size: 12px;
  color: #64748b;
  margin-top: 4px;
}
.scene-count {
  font-size: 12px;
  color: #2563eb;
  margin-top: 8px;
}
.all-card {
  flex: 0 0 auto;
  min-width: 150px;
}
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}
.filters,
.toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.filters input,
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
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 120;
}
.modal-box {
  width: 520px;
  max-width: calc(100vw - 32px);
  max-height: calc(100vh - 48px);
  overflow-y: auto;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2);
}
.modal-head {
  padding: 16px 20px;
  font-weight: 600;
  font-size: 16px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid #eef1f6;
}
.modal-body {
  padding: 18px 20px;
  font-size: 14px;
}
.modal-foot {
  padding: 14px 0 0;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.neighbor-item {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 8px 10px;
  margin-top: 6px;
  border-radius: 8px;
  background: #f8fafc;
  font-size: 13px;
}
.neighbor-dir {
  color: #2563eb;
  font-weight: 700;
}
.neighbor-rel {
  background: #eef4ff;
  color: #2563eb;
  border-radius: 6px;
  padding: 2px 7px;
  font-size: 11px;
}
.neighbor-name {
  color: #334155;
}
.form-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 14px;
}
.form-row label {
  font-size: 13px;
  color: #334155;
  font-weight: 500;
}
.form-row select,
.form-row input {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 14px;
  background: #fff;
}
.import-result {
  background: #f8fafc;
  border-radius: 10px;
  padding: 10px 12px;
  font-size: 13px;
}
.import-errors {
  color: #dc2626;
  margin-top: 6px;
  line-height: 1.8;
}
.success-tip {
  background: #ecfdf5;
  color: #047857;
  border-radius: 10px;
  padding: 10px 14px;
  font-size: 14px;
  margin-bottom: 14px;
}
</style>
