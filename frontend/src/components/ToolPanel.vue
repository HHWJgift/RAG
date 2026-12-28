<template>
  <div v-if="panelVisible" class="tool-mask" @click.self="closeToolPanel">
    <div class="tool-panel" role="dialog" aria-modal="true" aria-label="工具集" tabindex="-1">
      <div class="tool-head">
        <div class="tool-head-title">
          <span class="tool-head-icon">🛠</span>
          <div>
            <h2>工具集</h2>
            <p>选择工具、填写参数并执行，结果由工具生成</p>
          </div>
        </div>
        <button class="tool-close" aria-label="关闭工具面板" @click="closeToolPanel">×</button>
      </div>

      <div class="tool-body">
        <div v-if="toolsLoading" class="tool-state">工具清单加载中…</div>
        <div v-else-if="toolsError" class="tool-state error">{{ toolsError }}</div>
        <template v-else>
          <!-- 工具选择区：数据来自工具清单接口 -->
          <div class="tool-tabs" role="tablist" aria-label="选择工具">
            <button
              v-for="t in tools"
              :key="t.name"
              type="button"
              role="tab"
              class="tool-tab"
              :class="{ active: selectedName === t.name }"
              :aria-selected="selectedName === t.name"
              @click="selectTool(t.name)"
            >
              {{ t.label }}
            </button>
          </div>
          <p v-if="selectedTool" class="tool-desc">{{ selectedTool.description }}</p>

          <!-- 按所选工具动态生成参数表单 -->
          <form v-if="selectedTool" class="tool-form" @submit.prevent="invokeTool">
            <div v-for="p in selectedTool.params" :key="p.name" class="form-row">
              <label :for="`tool-param-${p.name}`">
                {{ p.label }}
                <span v-if="p.required" class="required">*</span>
              </label>
              <select
                v-if="p.type === 'select'"
                :id="`tool-param-${p.name}`"
                v-model="formValues[p.name]"
                :disabled="running"
              >
                <option v-for="opt in p.options || []" :key="opt" :value="opt">{{ opt }}</option>
              </select>
              <textarea
                v-else-if="p.type === 'textarea'"
                :id="`tool-param-${p.name}`"
                v-model="formValues[p.name]"
                :placeholder="p.placeholder || ''"
                :disabled="running"
                rows="3"
              ></textarea>
              <input
                v-else-if="p.type === 'file'"
                :id="`tool-param-${p.name}`"
                type="file"
                :accept="p.accept || ''"
                :disabled="running"
                @change="onFileChange(p.name, $event)"
              />
              <input
                v-else
                :id="`tool-param-${p.name}`"
                :type="p.type === 'number' ? 'number' : 'text'"
                v-model="formValues[p.name]"
                :placeholder="p.placeholder || ''"
                :disabled="running"
              />
            </div>

            <div class="form-actions">
              <button v-if="running" type="button" class="btn-cancel" @click="cancelInvoke">取消</button>
              <button v-else type="submit" class="btn-primary">执行工具</button>
            </div>
          </form>

          <!-- 调用状态与结果 -->
          <div v-if="running" class="tool-state waiting">
            <span class="spinner"></span> 正在执行「{{ selectedTool?.label }}」…
          </div>
          <div v-if="loadError" class="tool-state error">{{ loadError }}</div>

          <div v-if="result" class="tool-result">
            <div class="result-head">
              <span class="result-tag">该结果由工具生成 · {{ result.tool }}</span>
              <span class="result-elapsed">{{ result.elapsed_ms }} ms</span>
            </div>

            <div v-if="result.status === 'error'" class="result-error">
              执行失败：{{ result.error || '未知错误' }}
            </div>
            <template v-else>
              <!-- 图片 -->
              <div v-if="result.result_type === 'image'" class="result-image">
                <img :src="result.data?.url" :alt="result.data?.caption || '工具生成图片'" />
                <p v-if="result.data?.caption">{{ result.data.caption }}</p>
              </div>
              <!-- 表格 -->
              <div v-else-if="result.result_type === 'table'" class="result-table">
                <table>
                  <thead>
                    <tr><th v-for="col in result.data?.columns || []" :key="col">{{ col }}</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, i) in result.data?.rows || []" :key="i">
                      <td v-for="(cell, j) in row" :key="j">{{ cell }}</td>
                    </tr>
                  </tbody>
                </table>
                <p v-if="result.data?.summary" class="result-summary">{{ result.data.summary }}</p>
              </div>
              <!-- 流程图 -->
              <div v-else-if="result.result_type === 'mermaid'" class="result-mermaid">
                <div v-html="renderFlowchart(result.data?.code)"></div>
                <details><summary>查看 Mermaid 源码</summary><pre>{{ result.data?.code }}</pre></details>
              </div>
              <!-- 文本 -->
              <div v-else class="result-text">{{ result.data?.content || '（无内容）' }}</div>
            </template>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { useKnowledge } from '../composables/useKnowledgeBase'

const {
  panelVisible,
  tools,
  toolsLoading,
  toolsError,
  selectedName,
  selectedTool,
  formValues,
  running,
  result,
  loadError,
  closeToolPanel,
  selectTool,
  invokeTool,
  cancelInvoke
} = useKnowledge()

function onFileChange(name, event) {
  const file = event.target.files?.[0] || ''
  formValues.value[name] = file
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

// 轻量解析 flowchart TD / graph LR 的 "A[文本] --> B[文本]"，渲染为 SVG 节点图
function renderFlowchart(code) {
  const lines = String(code || '')
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l && !/^(flowchart|graph)\s/i.test(l))
  const nodes = []
  const edges = []
  const nodeMap = new Map()
  function addNode(id, label) {
    if (!nodeMap.has(id)) {
      nodeMap.set(id, { id, label: label || id })
      nodes.push(nodeMap.get(id))
    }
  }
  for (const line of lines) {
    const parts = line.split('-->')
    if (parts.length < 2) continue
    const parse = (seg) => {
      const m = seg.trim().match(/^([A-Za-z0-9_]+)(?:\[(.+)\])?$/)
      return m ? { id: m[1], label: m[2] } : null
    }
    for (let i = 0; i < parts.length - 1; i++) {
      const a = parse(parts[i])
      const b = parse(parts[i + 1])
      if (a && b) {
        addNode(a.id, a.label)
        addNode(b.id, b.label)
        edges.push([a.id, b.id])
      }
    }
  }
  if (!nodes.length) return '<p class="flow-empty">暂无可渲染的流程图</p>'
  const nodeW = 140
  const nodeH = 44
  const gapY = 26
  const width = nodeW + 80
  const height = nodes.length * nodeH + (nodes.length - 1) * gapY + 40
  const pos = new Map()
  nodes.forEach((n, i) => pos.set(n.id, { x: 40, y: 20 + i * (nodeH + gapY) }))
  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`
  svg += '<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#64748b"/></marker></defs>'
  for (const [from, to] of edges) {
    const p1 = pos.get(from)
    const p2 = pos.get(to)
    if (!p1 || !p2) continue
    const y1 = p1.y + nodeH
    const y2 = p2.y
    svg += `<line x1="${p1.x + nodeW / 2}" y1="${y1}" x2="${p2.x + nodeW / 2}" y2="${y2 - 4}" stroke="#64748b" stroke-width="1.5" marker-end="url(#arrow)"/>`
  }
  nodes.forEach((n) => {
    const p = pos.get(n.id)
    svg += `<rect x="${p.x}" y="${p.y}" width="${nodeW}" height="${nodeH}" rx="10" fill="#eff6ff" stroke="#bfdbfe"/>`
    svg += `<text x="${p.x + nodeW / 2}" y="${p.y + nodeH / 2 + 5}" font-size="13" fill="#1e293b" text-anchor="middle">${escapeHtml(n.label)}</text>`
  })
  svg += '</svg>'
  return svg
}
</script>

<style scoped>
.tool-mask {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 130;
}
.tool-panel {
  width: 660px;
  max-width: calc(100vw - 32px);
  max-height: calc(100vh - 48px);
  display: flex;
  flex-direction: column;
  background: #fff;
  border-radius: 18px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2);
  overflow: hidden;
}
.tool-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border-bottom: 1px solid #eef1f6;
}
.tool-head-title {
  display: flex;
  align-items: center;
  gap: 12px;
}
.tool-head-icon {
  font-size: 22px;
}
.tool-head h2 {
  font-size: 17px;
  margin: 0;
}
.tool-head p {
  font-size: 12px;
  color: #94a3b8;
  margin: 2px 0 0;
}
.tool-close {
  border: none;
  background: none;
  font-size: 22px;
  color: #94a3b8;
  cursor: pointer;
  line-height: 1;
}
.tool-close:hover {
  color: #334155;
}
.tool-body {
  padding: 18px 20px 22px;
  overflow-y: auto;
}
.tool-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.tool-tab {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #475569;
  border-radius: 999px;
  padding: 7px 14px;
  font-size: 13px;
  cursor: pointer;
}
.tool-tab.active {
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  border-color: transparent;
  color: #fff;
}
.tool-desc {
  font-size: 12px;
  color: #64748b;
  margin: 12px 0 14px;
}
.tool-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.form-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.form-row label {
  font-size: 13px;
  color: #334155;
  font-weight: 500;
}
.required {
  color: #dc2626;
}
.form-row input,
.form-row select,
.form-row textarea {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 14px;
  font-family: inherit;
  background: #fff;
}
.form-row textarea {
  resize: vertical;
}
.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
}
.btn-primary,
.btn-cancel {
  border-radius: 10px;
  padding: 9px 18px;
  font-size: 14px;
  cursor: pointer;
}
.btn-primary {
  border: none;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
}
.btn-cancel {
  border: 1px solid #e2e8f0;
  background: #fff;
  color: #334155;
}
.tool-state {
  margin-top: 14px;
  font-size: 13px;
  color: #64748b;
  display: flex;
  align-items: center;
  gap: 8px;
}
.tool-state.error {
  color: #dc2626;
}
.spinner {
  width: 14px;
  height: 14px;
  border: 2px solid #cbd5e1;
  border-top-color: #2563eb;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to { transform: rotate(360deg); }
}
.tool-result {
  margin-top: 18px;
  border: 1px solid #eef1f6;
  border-radius: 14px;
  padding: 14px 16px;
  background: #f8fafc;
}
.result-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.result-tag {
  display: inline-block;
  font-size: 12px;
  background: #eef4ff;
  color: #2563eb;
  border-radius: 6px;
  padding: 3px 8px;
  font-weight: 500;
}
.result-elapsed {
  font-size: 11px;
  color: #94a3b8;
}
.result-error {
  color: #dc2626;
  font-size: 13px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 10px;
  padding: 10px 12px;
}
.result-image img {
  max-width: 100%;
  border-radius: 10px;
  display: block;
}
.result-image p,
.result-summary {
  font-size: 12px;
  color: #64748b;
  margin: 8px 0 0;
}
.result-table {
  overflow-x: auto;
}
.result-table table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  background: #fff;
}
.result-table th,
.result-table td {
  border: 1px solid #eef1f6;
  padding: 8px 10px;
  text-align: left;
}
.result-table th {
  background: #f1f5f9;
  color: #64748b;
}
.result-text {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.7;
  color: #334155;
  background: #fff;
  border-radius: 10px;
  padding: 12px 14px;
}
.result-mermaid {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}
.result-mermaid details {
  align-self: flex-start;
  font-size: 12px;
  color: #64748b;
}
.result-mermaid pre {
  margin: 6px 0 0;
  white-space: pre-wrap;
  font-size: 12px;
}
</style>
